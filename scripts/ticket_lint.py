"""Mechanical ticket checks T1-T7 subset: coverage, scope, size, gate presence.

Dispatch fields: every ticket declares Harness, Lane, Model, Effort,
Paid (yes/no) and Approval; Paid=yes requires a real Approval value
(empty, '-', 'none' and 'n/a' never count). Every ticket must also carry
a Rules block with content. When supplied, Difficulty must be S, M or L.
"""
import argparse, re, sys
from pathlib import Path

EFFORTS = {'low', 'medium', 'high', 'xhigh', 'max', 'thinking'}
NO_APPROVAL = {'', '-', 'none', 'no', 'not-required', 'n/a', 'na',
               'not-applicable', 'not applicable'}
NON_BUILDER_LANES = ('text', 'ticket', 'delivery-test')


def ticket_fields(text):
    fields = {}
    for key in ('Harness', 'Lane', 'Model', 'Effort', 'Paid', 'Approval', 'Difficulty'):
        m = re.search(rf'^[ \t]*{re.escape(key)}[ \t]*:[ \t]*(.+?)[ \t]*$', text, re.I | re.M)
        fields[key] = m.group(1).strip() if m else None
    return fields


def _no_approval(value):
    v = value.strip().lower() if value else ''
    return v in NO_APPROVAL or v.startswith('<')


def _has_rules(text):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r'^Rules:\s*(.*)$', line)
        if m:
            return bool(m.group(1).strip()) or any(l.strip() for l in lines[i + 1:])
    return False


def rules_block(text):
    """Normalized Rules block: from the '^Rules:' line to EOF, rstrip per
    line, trailing blank lines removed. None when there is no Rules line."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r'^Rules:', line):
            block = [l.rstrip() for l in lines[i:]]
            while block and not block[-1].strip():
                block.pop()
            return '\n'.join(block)
    return None


def canonical_rules(lane=None):
    name = ('ticket-text.md'
            if lane and str(lane).strip().lower() in NON_BUILDER_LANES
            else 'ticket.md')
    template = (Path(__file__).resolve().parent.parent / 'templates' / name
                ).read_text(encoding='utf-8')
    return rules_block(template)


def rules_errors(text):
    block = rules_block(text)
    if block is None:
        return ['missing Rules']
    first, *rest = block.splitlines()
    if not first[len('Rules:'):].strip() and not any(l.strip() for l in rest):
        return ['missing Rules']
    return [] if block == canonical_rules(ticket_fields(text)['Lane']) else [
        'Rules differs from canonical template']


def dispatch_field_errors(text, require_approval=True):
    """Missing or invalid dispatch field errors, without a name prefix."""
    f = ticket_fields(text)
    errors = []
    for key in ('Harness', 'Lane', 'Model'):
        if not f[key] or f[key].startswith('<'):
            errors.append(f'missing {key}')
    for key in f:
        if len(re.findall(rf'^[ \t]*{re.escape(key)}[ \t]*:', text, re.I | re.M)) > 1:
            errors.append(f'duplicate {key}')
    if re.search(r'^[ \t]*Difficulty[ \t]*:', text, re.I | re.M):
        difficulty = f['Difficulty'] or ''
        if difficulty.upper() not in ('S', 'M', 'L'):
            errors.append(f"invalid Difficulty: {difficulty or '(empty)'}")
    if not f['Effort']:
        errors.append('missing Effort')
    elif f['Effort'].lower() not in EFFORTS:
        errors.append(f"invalid Effort: {f['Effort']}")
    if not f['Paid']:
        errors.append('missing Paid')
    elif f['Paid'].lower() not in ('yes', 'no'):
        errors.append(f"invalid Paid: {f['Paid']}")
    if require_approval and (not f['Approval'] or f['Approval'].startswith('<')):
        errors.append('missing Approval')
    if require_approval and (f['Paid'] or '').lower() == 'yes':
        v = (f['Approval'] or '').strip().lower()
        approved_rest = v[len('approved'):].strip(' :') if v.startswith('approved') else ''
        owner_approved = re.fullmatch(
            r'owner-approved-\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*', v)
        if v == 'approved' or owner_approved or (
                v.startswith(('approved:', 'approved ')) and approved_rest):
            pass
        elif v == 'rejected' or v.startswith('rejected:'):
            errors.append('Approval rejected')
        else:
            errors.append('Paid=yes without Approval')
    return errors

def may_touch(text):
    """Bullets directly under `May touch:`, up to the first non-bullet line."""
    paths, inside = [], False
    for line in text.splitlines():
        if line.strip() == 'May touch:':
            inside = True
            continue
        if not inside:
            continue
        if not line.startswith('- '):
            break
        words = line[2:].split()
        if words:
            paths.append(words[0])
    return paths

def check_ids(text):
    return [(cid, ctext.strip()) for cid, ctext in
            re.findall(r'^-\s+(C-\d+):\s*(.+)$', text, re.M)]

def _allowed(path, allows):
    # A trailing slash is a directory prefix; anything else is one exact file.
    return any(path.startswith(a) if a.endswith('/') else path == a for a in allows)

def lint(plan_text, ticket_texts, milestone_paths, frozen):
    errors = []
    plan_checks = dict(re.findall(r'^(C-\d+):\s*(.+)$', plan_text, re.M))
    seen = {}
    for name, text in ticket_texts.items():
        if 'Milestone:' not in text:
            errors.append(f'{name}: missing Milestone')
        if 'Gate:' not in text:
            errors.append(f'{name}: missing Gate')
        if not _has_rules(text):
            errors.append(f'{name}: missing Rules')
        errors += [f'{name}: {e}' for e in dispatch_field_errors(text)]
        paths = may_touch(text)
        if not paths:
            errors.append(f'{name}: missing May touch')
        tasks = re.findall(r'^\d+\.\s', text, re.M)
        if len(tasks) > 5:
            errors.append(f'{name}: more than 5 tasks')
        for path in paths:
            if path in frozen:
                errors.append(f'{name}: frozen file in May touch: {path}')
            elif milestone_paths and not _allowed(path, milestone_paths):
                errors.append(f'{name}: path outside milestone: {path}')
        for cid, ctext in check_ids(text):
            seen[cid] = ctext
            if cid in plan_checks and plan_checks[cid].strip() != ctext:
                errors.append(f'{name}: check {cid} text differs from PLAN')
    missing = set(plan_checks) - set(seen)
    if missing:
        errors.append(f'uncovered plan checks: {sorted(missing)}')
    return errors

def _ticket_paths(args):
    paths = []
    for arg in args:
        p = Path(arg)
        paths.extend(sorted(p.glob('*.md')) if p.is_dir() else [p])
    return paths

def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Ticket lint: coverage, scope, size and gate presence.')
    parser.add_argument('plan')
    parser.add_argument('tickets', nargs='+', help='ticket file or a directory of *.md')
    parser.add_argument('--allow', default='', help='comma-separated allowed paths')
    parser.add_argument('--frozen', default='', help='comma-separated frozen paths')
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    plan = Path(args.plan).read_text(encoding='utf-8')
    tickets = {str(p): p.read_text(encoding='utf-8') for p in _ticket_paths(args.tickets)}
    allows = [p for p in args.allow.split(',') if p]
    frozen = [p for p in args.frozen.split(',') if p]
    errs = lint(plan, tickets, allows, frozen)
    print('\n'.join(errs) if errs else 'PASS')
    return 1 if errs else 0

if __name__ == '__main__':
    sys.exit(main())
