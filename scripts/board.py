"""Work-package board: init/reconcile/plan/transition/accept over <jobdir>/BOARD.md.

confirm-goal: Muse records goal confirmation from the owner's verbatim words.
accept: the ONLY path to DONE — mechanical proof of one package (dispatch
event, git-derived refs, May-touch scope, Return, red-green Gate) recorded as
hash-chained events under the per-job store lock.
"""
import argparse, csv, hashlib, io, json, os, re, shutil, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heartbeat
import store

HEADER = '| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |'
SEPARATOR = '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |'
STATUSES = {'TODO', 'RUNNING', 'VERIFY', 'DONE', 'BLOCKED', 'STOPPED'}
ALLOWED = {
    'TODO': {'RUNNING', 'BLOCKED', 'STOPPED'},
    'RUNNING': {'VERIFY', 'TODO', 'BLOCKED', 'STOPPED'},
    'VERIFY': {'DONE', 'TODO', 'BLOCKED', 'STOPPED'},
    'BLOCKED': {'TODO', 'STOPPED'},
    'STOPPED': {'TODO'},
    'DONE': set(),
}
WP_RE = re.compile(r'WP-\d+')
FIELD_RE = re.compile(r'^([A-Za-z][A-Za-z0-9 _/-]*):\s*(.*)$')
CHECK_RE = re.compile(r'-?\s*(C-\d+):')


def now_iso():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sanitize_cell(value):
    s = str(value).replace('|', '/').replace('\r', ' ').replace('\n', ' ').strip()
    return s or '-'


def norm_path(p):
    s = str(p).strip().strip('`"\'')
    s = s.replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    s = re.sub(r'/+', '/', s)
    if len(s) > 1:
        s = s.rstrip('/')
    return s.strip()


def norm_read(s):
    s = str(s).strip().strip('`"\'').strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    return re.sub(r'\s+', ' ', s).strip().strip('`"\'').strip()


def _is_abs_lock(p):
    s = str(p).strip().strip('`"\'').replace('\\', '/')
    return bool(re.match(r'^[A-Za-z]:', s)) or s.startswith('/')


def _lock_base(p):
    """Normalized lock path for overlap: casefold, lexical . / .. resolution,
    glob segment truncates to its directory. Returns (base, escaped, absolute)."""
    raw = str(p).strip().strip('`"\'').replace('\\', '/')
    absolute = _is_abs_lock(raw)
    s = re.sub(r'^[A-Za-z]:', '', raw)
    s = s.lstrip('/')
    parts = []
    escaped = False
    for part in s.split('/'):
        if not part or part == '.':
            continue
        if any(ch in part for ch in '*?['):
            break
        if part == '..':
            if parts:
                parts.pop()
            else:
                escaped = True
            continue
        parts.append(part.casefold())
    base = '/'.join(parts)
    return base, escaped, absolute


def path_lock_error(p):
    _base, escaped, absolute = _lock_base(p)
    if absolute:
        return f'absolute path lock: {p}'
    if escaped:
        return f'escaping path lock: {p}'
    return None


def overlaps(a, b):
    a_base, _ae, _aa = _lock_base(a)
    b_base, _be, _ba = _lock_base(b)
    if not a_base or not b_base:
        # empty/glob-at-root: treat as overlapping anything only when same emptiness
        return (not a_base and not b_base)
    return a_base == b_base or a_base.startswith(b_base + '/') or b_base.startswith(a_base + '/')


def collapse_ws(s):
    return ' '.join(str(s).replace('`', '').split())


def derive_resource(gate, raw, has_raw):
    v = collapse_ws(raw) if has_raw else ''
    if v and v.lower() not in ('-', 'none'):
        return v
    g = collapse_ws(gate)
    if not g:
        return None
    if 'pytest' in g.lower() or 'unittest' in g.lower():
        return 'test-suite'
    return g


def _parse_spec_text(text, wp):
    depends, may, gate_parts, checks, reads = [], [], [], [], []
    gate_resource_raw, has_gate_resource = '', False
    plan_rev = ''
    goal_parts = []
    in_may = in_reads = in_checks = gate_active = goal_active = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if goal_active:
            if stripped and raw[:1] in (' ', chr(9)):
                goal_parts.append(stripped)
                continue
            goal_active = False
        if gate_active:
            if stripped and raw[:1] in (' ', '\t'):
                gate_parts.append(stripped)
                continue
            gate_active = False
        if not stripped or stripped.startswith('#'):
            continue
        if in_checks:
            cm = CHECK_RE.match(stripped)
            if cm:
                if cm.group(1) not in checks:
                    checks.append(cm.group(1))
                continue
        m = FIELD_RE.match(stripped)
        if m and not stripped.startswith('-'):
            field = ' '.join(m.group(1).strip().lower().split())
            rest = m.group(2).strip()
            if field == 'may touch':
                in_may, in_reads, in_checks = True, False, False
                for tok in rest.split(',') if rest else []:
                    for word in tok.split():
                        np = norm_path(word)
                        if np and np.lower() not in ('none', '-') and np not in may:
                            may.append(np)
                continue
            in_may = False
            if field in ('read', 'reads'):
                in_reads, in_checks = True, False
                for part in re.split(r'[;,]', rest):
                    nr = norm_read(part)
                    if nr and nr.lower() not in ('none', '-') and nr not in reads:
                        reads.append(nr)
            elif field == 'checks':
                in_checks, in_reads = True, False
                for cid in re.findall(r'C-\d+', rest):
                    if cid not in checks:
                        checks.append(cid)
            elif field == 'plan rev':
                in_reads = in_checks = False
                words = rest.split()
                plan_rev = words[0].strip('`"\'') if words else ''
            elif field == 'depends on':
                in_reads = in_checks = False
                for tok in WP_RE.findall(rest):
                    if tok not in depends:
                        depends.append(tok)
            elif field == 'gate resource':
                in_reads = in_checks = False
                has_gate_resource, gate_resource_raw = True, rest
            elif field == 'goal':
                in_reads = in_checks = False
                goal_parts = [rest] if rest else []
                goal_active = True
            elif field == 'gate':
                in_reads = in_checks = False
                gate_parts = [rest] if rest else []
                gate_active = True
            else:
                in_reads = in_checks = False
            continue
        if in_may and stripped.startswith('-'):
            content = stripped[1:].strip()
            if content:
                np = norm_path(content.split(',')[0].split()[0]) if content.split() else ''
                if np and np.lower() not in ('none', '-') and np not in may:
                    may.append(np)
            continue
        if in_reads and stripped.startswith('-'):
            nr = norm_read(stripped[1:].strip())
            if nr and nr.lower() not in ('none', '-') and nr not in reads:
                reads.append(nr)
            continue
    gate = ' '.join(' '.join(gate_parts).split())
    return {'wp': wp, 'depends': depends, 'may': may, 'gate': gate,
            'resource': derive_resource(gate, gate_resource_raw, has_gate_resource),
            'checks': sorted(checks), 'reads': reads, 'plan_rev': plan_rev, 'goal': collapse_ws(' '.join(goal_parts))}


def parse_ticket(path):
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    heading = re.search(r'^#\s*(WP-\d+)', text, re.M)
    stem = Path(path).stem if re.fullmatch(r'WP-\d+', Path(path).stem) else None
    wp = stem or (heading.group(1) if heading else Path(path).stem)
    return _parse_spec_text(text, wp)


def parse_plan(path):
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    lines = text.splitlines()
    heads = []
    for i, raw in enumerate(lines):
        m = re.match(r'^#{1,4}\s*(WP-\d+)\b', raw.strip())
        if m:
            heads.append((i, m.group(1)))
    top_lines = lines[:heads[0][0]] if heads else lines
    rev, frozen, global_checks = '', [], []
    goal_milestone = design_anchors = ''
    in_frozen = in_checks = False
    for raw in top_lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith('#'):
            continue
        if in_checks:
            cm = CHECK_RE.match(stripped)
            if cm:
                if cm.group(1) not in global_checks:
                    global_checks.append(cm.group(1))
                continue
        m = FIELD_RE.match(stripped)
        if m and not stripped.startswith('-'):
            field = ' '.join(m.group(1).strip().lower().split())
            rest = m.group(2).strip()
            if field == 'plan rev':
                words = rest.split()
                rev = words[0].strip('`"\'') if words else ''
                in_frozen = in_checks = False
            elif field == 'frozen':
                in_frozen, in_checks = True, False
                for tok in rest.split(',') if rest else []:
                    for word in tok.split():
                        np = norm_path(word)
                        if np and np.lower() not in ('none', '-') and np not in frozen:
                            frozen.append(np)
            elif field == 'checks':
                in_checks, in_frozen = True, False
                cm = re.match(r'(C-\d+):', rest)
                if cm and cm.group(1) not in global_checks:
                    global_checks.append(cm.group(1))
            elif field == 'goal milestone':
                goal_milestone = collapse_ws(rest)
                in_frozen = in_checks = False
            elif field == 'design anchors':
                design_anchors = rest.strip()
                in_frozen = in_checks = False
            else:
                in_frozen = in_checks = False
            continue
        if in_frozen and stripped.startswith('-'):
            content = stripped[1:].strip()
            if content:
                np = norm_path(content.split(',')[0].split()[0]) if content.split() else ''
                if np and np.lower() not in ('none', '-') and np not in frozen:
                    frozen.append(np)
    wps, order, duplicates = {}, [], []
    for idx, (start, wp) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        spec = _parse_spec_text('\n'.join(lines[start:end]), wp)
        if wp in wps:
            if wp not in duplicates:
                duplicates.append(wp)
            continue
        wps[wp] = spec
        order.append(wp)
    return {'rev': rev, 'frozen': frozen, 'wps': wps, 'order': order,
            'duplicates': duplicates, 'global_checks': global_checks, 'goal_milestone': goal_milestone, 'design_anchors': design_anchors}


def parse_tickets(jobdir):
    tickets, flags = {}, []
    tdir = Path(jobdir) / 'tickets'
    files = sorted(tdir.glob('*.md')) if tdir.is_dir() else []
    for path in files:
        t = parse_ticket(path)
        if t['wp'] in tickets:
            flags.append(f"FLAG {t['wp']}: duplicate WP ({path.name})")
            continue
        tickets[t['wp']] = t
    return tickets, flags


def compute_waves(tickets):
    waves, cycles, seen_cycles, stack = {}, [], set(), []

    def visit(wp):
        if wp in waves:
            return waves[wp]
        if wp in stack:
            cyc = stack[stack.index(wp):] + [wp]
            key = frozenset(cyc)
            if key not in seen_cycles:
                seen_cycles.add(key)
                cycles.append(cyc)
            return None
        stack.append(wp)
        unresolved, maxw = False, 0
        for dep in tickets[wp]['depends']:
            if dep not in tickets:
                unresolved = True
            else:
                dw = visit(dep)
                if dw is None:
                    unresolved = True
                else:
                    maxw = max(maxw, dw)
        stack.pop()
        waves[wp] = None if unresolved else maxw + 1
        return waves[wp]

    for wp in sorted(tickets):
        visit(wp)
    return waves, cycles


def compute_conflicts(tickets):
    conf = {wp: set() for wp in tickets}
    for a, b in combinations(sorted(tickets), 2):
        ta, tb = tickets[a], tickets[b]
        hit = any(overlaps(p, q) for p in ta['may'] for q in tb['may'])
        if not hit and ta['resource'] and tb['resource'] and ta['resource'] == tb['resource']:
            hit = True
        if hit:
            conf[a].add(b)
            conf[b].add(a)
    return {wp: sorted(s) for wp, s in conf.items()}


def wave_flags(tickets, waves, cycles):
    flags = []
    cycle_members = set()
    for cyc in cycles:
        cycle_members.update(cyc)
    for wp in sorted(tickets):
        for dep in tickets[wp]['depends']:
            if dep not in tickets:
                flags.append(f'FLAG {wp}: missing dependency {dep}')
    for cyc in sorted(cycles, key=lambda c: c[0]):
        flags.append(f"FLAG cycle: {' -> '.join(cyc)}")
    for wp in sorted(tickets):
        if waves.get(wp) is not None or wp in cycle_members:
            continue
        if any(d not in tickets for d in tickets[wp]['depends']):
            continue
        bad = next((d for d in tickets[wp]['depends']
                    if d in tickets and waves.get(d) is None), None)
        if bad:
            flags.append(f'FLAG {wp}: unresolved dependency {bad}')
    return flags


def frozen_flags(tickets, frozen):
    flags = []
    for wp in sorted(tickets):
        for p in tickets[wp]['may']:
            for f in frozen:
                if overlaps(p, f):
                    flags.append(f'FLAG {wp}: frozen overlap {p}')
                    break
    return flags


def parse_frozen(s):
    return [norm_path(x) for x in str(s).split(',') if x.strip()]


def plan_lint(plan, frozen=()):
    flags = []
    wps = plan['wps']
    if not plan.get('goal_milestone'):
        flags.append('FLAG PLAN: missing Goal milestone')
    if not plan.get('design_anchors'):
        flags.append('FLAG PLAN: missing Design anchors')
    merged = list(plan.get('frozen', []))
    for f in frozen:
        if f not in merged:
            merged.append(f)
    waves, cycles = compute_waves(wps)
    flags.extend(wave_flags(wps, waves, cycles))
    flags.extend(frozen_flags(wps, merged))
    assigned = {}
    for wp in sorted(wps):
        if not wps[wp]['may']:
            flags.append(f'FLAG {wp}: missing May touch')
        for pth in wps[wp]['may']:
            err = path_lock_error(pth)
            if err:
                flags.append(f'FLAG {wp}: {err}')
        if not wps[wp]['gate'].strip('`"\' '):
            flags.append(f'FLAG {wp}: missing Gate')
        if not wps[wp].get('goal'):
            flags.append(f'FLAG {wp}: missing Goal')
        if len(wps[wp].get('goal', '')) > 240:
            flags.append(f'FLAG {wp}: Goal too long')
        if len(wps[wp].get('goal', '')) > 240:
            flags.append(f'FLAG {wp}: Goal too long')
        for cid in wps[wp].get('checks', []):
            assigned.setdefault(cid, []).append(wp)
    for cid in sorted(assigned):
        if len(assigned[cid]) > 1:
            flags.append(f"FLAG {cid}: duplicate Check assignment ({', '.join(assigned[cid])})")
    for cid in plan.get('global_checks', []):
        if cid not in assigned:
            flags.append(f'FLAG {cid}: missing Check assignment')
    return flags


def ticket_state(wp, tickets, plan):
    if wp not in tickets:
        return 'MISSING'
    t = tickets[wp]
    if not t['may'] or not t['gate'].strip('`"\' '):
        return 'STALE'
    if not t.get('goal'):
        return 'STALE'
    if plan is None:
        return 'LINTED'
    if wp not in plan['wps']:
        return 'STALE'
    p = plan['wps'][wp]
    if set(t['depends']) != set(p['depends']):
        return 'STALE'
    if set(t['may']) != set(p['may']):
        return 'STALE'
    if t['resource'] != p['resource']:
        return 'STALE'
    if set(t.get('checks', [])) != set(p.get('checks', [])):
        return 'STALE'
    if t.get('goal', '') != p.get('goal', ''):
        return 'STALE'
    if p.get('reads') or t.get('reads'):
        if set(t.get('reads', [])) != set(p.get('reads', [])):
            return 'STALE'
    if plan.get('rev') and t.get('plan_rev') and plan['rev'] != t['plan_rev']:
        return 'STALE'
    return 'LINTED'


def load_plan(job, explicit=None):
    p = Path(explicit) if explicit else Path(job) / 'PLAN.md'
    if not p.is_file():
        return None
    return parse_plan(p)


def wp_tokens(cell):
    out = []
    for tok in WP_RE.findall(cell or ''):
        if tok not in out:
            out.append(tok)
    return out


def parse_board(path):
    rows = []
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        s = line.strip()
        if not s.startswith('|'):
            continue
        body = s[1:]
        if body.endswith('|'):
            body = body[:-1]
        cells = [c.strip() for c in body.split('|')]
        if not cells or cells[0] == 'WP':
            continue
        if all(re.fullmatch(r':?-{3,}:?', c) for c in cells):
            continue
        if len(cells) < 9:
            cells += ['-'] * (9 - len(cells))
        if len(cells) == 9:
            cells.append('-')
        elif len(cells) > 10:
            cells = cells[:8] + ['|'.join(cells[8:-1]).strip(), cells[-1]]
        if not cells[0]:
            continue
        try:
            attempt = int(cells[6])
        except ValueError:
            attempt = 0
        rows.append({
            'wp': cells[0], 'status': cells[1].upper(), 'wave': cells[2] or '-',
            'depends': wp_tokens(cells[3]), 'conflicts': wp_tokens(cells[4]),
            'owner': cells[5] or '-', 'attempt': attempt,
            'updated': cells[7] or '-', 'note': cells[8] or '-',
            'ticket': cells[9] or '-',
        })
    return rows


def format_row(r):
    depends = ', '.join(r['depends']) or '-'
    conflicts = ', '.join(r['conflicts']) or '-'
    return (f"| {r['wp']} | {r['status']} | {r['wave'] or '-'} | {depends} | {conflicts} "
            f"| {sanitize_cell(r['owner'])} | {r['attempt']} | {r['updated'] or '-'} "
            f"| {sanitize_cell(r['note'])} | {sanitize_cell(r.get('ticket', '-'))} |")


def write_board(path, rows):
    text = '\n'.join([HEADER, SEPARATOR] + [format_row(r) for r in rows]) + '\n'
    Path(path).write_text(text, encoding='utf-8')


def parse_time(s):
    s = str(s).strip().strip('`"\'')
    if not s or s == '-':
        return None
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


GOAL_LABELS = ('Goal', 'Done means', 'Not-count example')


def _goal_lines_and_error(jobdir):
    plan_path = Path(jobdir) / 'PLAN.md'
    if not plan_path.is_file():
        return None, 'PLAN.md missing'
    text = plan_path.read_text(encoding='utf-8', errors='replace')
    lines = text.splitlines()
    head_idx = next((i for i, raw in enumerate(lines)
                     if re.match(r'^#{1,4}\s*(WP-\d+)\b', raw.strip())), None)
    top = lines[:head_idx] if head_idx is not None else lines
    found = {}
    for raw in top:
        stripped = raw.strip()
        for label in GOAL_LABELS:
            if label not in found and stripped.startswith(f'{label}:'):
                found[label] = raw
    for label in GOAL_LABELS:
        raw = found.get(label)
        value = raw.strip()[len(label) + 1:].strip() if raw is not None else ''
        if raw is None or not value or value == '-' or value.lower() == 'none' \
                or value.startswith('<'):
            return None, f'missing or invalid {label} field in PLAN.md'
    return [found[label] for label in GOAL_LABELS], None


def _goal_precheck_error(jobdir):
    req = Path(jobdir) / 'GOAL-REQUEST.md'
    if not req.is_file():
        return 'GOAL-REQUEST.md missing'
    if not req.read_bytes().strip():
        return 'GOAL-REQUEST.md empty'
    intent = Path(jobdir) / 'INTENT.md'
    if not intent.is_file():
        return 'INTENT.md missing'
    if not intent.read_bytes().strip():
        return 'INTENT.md empty'
    _lines, err = _goal_lines_and_error(jobdir)
    if err:
        return err
    requests = _intent_request_numbers(jobdir)
    if requests:
        covered = _plan_covered_numbers(jobdir)
        uncovered = sorted(set(requests) - set(covered))
        if uncovered:
            return f'R{uncovered[0]} uncovered'
    return None


def compute_goal_hash(jobdir):
    """Goal hash = GOAL-REQUEST + INTENT (required) + PLAN goal lines."""
    job = Path(jobdir)
    lines, err = _goal_lines_and_error(job)
    if err:
        raise ValueError(err)
    intent = job / 'INTENT.md'
    if not intent.is_file():
        raise ValueError('INTENT.md missing')
    payload = (job / 'GOAL-REQUEST.md').read_bytes() + b'\n' \
        + '\n'.join(lines).encode('utf-8') + b'\n' + intent.read_bytes()
    return hashlib.sha256(payload).hexdigest()


def compute_plan_hash(jobdir):
    """Plan hash = whole PLAN (scope, frozen, gate, checks)."""
    plan = Path(jobdir) / 'PLAN.md'
    if not plan.is_file():
        raise ValueError('PLAN.md missing')
    return hashlib.sha256(plan.read_bytes()).hexdigest()


def _parse_confirmed_hashes(value):
    """Parse 'goal=<sha> plan=<sha> [locks=<sha>]' or legacy single '<sha>'."""
    v = str(value or '').strip()
    if not v:
        return '', '', ''
    m_goal = re.search(r'\bgoal=([0-9a-f]{64})\b', v)
    m_plan = re.search(r'\bplan=([0-9a-f]{64})\b', v)
    m_locks = re.search(r'\blocks=([0-9a-f]{64})\b', v)
    if m_goal or m_plan:
        return ((m_goal.group(1) if m_goal else ''),
                (m_plan.group(1) if m_plan else ''),
                (m_locks.group(1) if m_locks else ''))
    if re.fullmatch(r'[0-9a-f]{64}', v):
        return v, '', ''  # legacy single goal hash
    return '', '', ''


R_LINE_RE = re.compile(r'^\s*(?:[-*+]|\d+[.)])?\s*R(\d+)\s*:')
LOCK_APPROVAL_RE = re.compile(r'lock(?:s)?\s+change\s+approved\s*:\s*\S', re.I)
LOCKS_ENV = 'FACTORY_LOCKS_PATH'
LOCK_CHANGE_ERROR = ('lock change: core/locks.md differs from the confirmed state and '
                     'no owner words approve it (record "Lock change approved: '
                     '<verbatim words>" in INTENT.md or GOAL-REQUEST.md)')


def _locks_path():
    override = os.environ.get(LOCKS_ENV)
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / 'core' / 'locks.md'


def _locks_hash():
    path = _locks_path()
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ''


def _intent_request_numbers(jobdir):
    """R-numbers from INTENT lines of the form 'R<n>: <verbatim words>'."""
    intent = Path(jobdir) / 'INTENT.md'
    if not intent.is_file():
        return []
    numbers = []
    for line in intent.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.strip().startswith('<'):
            continue
        m = R_LINE_RE.match(line)
        if m:
            numbers.append(int(m.group(1)))
    return numbers


def _plan_covered_numbers(jobdir):
    """R-numbers declared on the PLAN top-level 'Covers requests:' line."""
    plan_path = Path(jobdir) / 'PLAN.md'
    if not plan_path.is_file():
        return []
    lines = plan_path.read_text(encoding='utf-8', errors='replace').splitlines()
    head_idx = next((i for i, raw in enumerate(lines)
                     if re.match(r'^#{1,4}\s*(WP-\d+)\b', raw.strip())), None)
    top = lines[:head_idx] if head_idx is not None else lines
    for raw in top:
        stripped = raw.strip()
        if stripped.startswith('Covers requests:'):
            return {int(n) for n in re.findall(r'\bR(\d+)\b', stripped)}
    return set()


def _lock_change_approved(jobdir):
    """Owner words approving a lock change, recorded by Muse in either file."""
    for name in ('GOAL-REQUEST.md', 'INTENT.md'):
        path = Path(jobdir) / name
        if path.is_file() and LOCK_APPROVAL_RE.search(
                path.read_text(encoding='utf-8', errors='replace')):
            return True
    return False


def _recorded_locks_hash(jobdir):
    state = Path(jobdir) / 'STATE.md'
    if not state.is_file():
        return ''
    for line in state.read_text(encoding='utf-8', errors='replace').splitlines():
        stripped = line.strip()
        if stripped.startswith('Goal confirmed hash:'):
            _goal, _plan, locks = _parse_confirmed_hashes(
                stripped[len('Goal confirmed hash:'):])
            return locks
    return ''


def _parse_confirmed_by(value, raw_line=''):
    # "declared by <name>" may appear in Goal confirmed at line or separately
    m = re.search(r'\bdeclared by\s+(\S+)', str(value or ''))
    if m:
        return m.group(1)
    m = re.search(r'\bdeclared by\s+(\S+)', str(raw_line or ''))
    if m:
        return m.group(1)
    v = str(value or '').strip()
    return v or ''


def goal_gate_error(jobdir):
    err = _goal_precheck_error(jobdir)
    if err:
        return err
    job = Path(jobdir)
    state = job / 'STATE.md'
    if not state.is_file():
        return 'STATE.md lacks Goal confirmed hash'
    values = {}
    at_raw = ''
    by_val = ''
    for line in state.read_text(encoding='utf-8', errors='replace').splitlines():
        stripped = line.strip()
        for key in ('Goal confirmed hash', 'Goal confirmed at', 'Goal confirmed by'):
            if key not in values and stripped.startswith(f'{key}:'):
                values[key] = stripped[len(key) + 1:].strip()
                if key == 'Goal confirmed at':
                    at_raw = stripped
        if stripped.startswith('Goal confirmed by:'):
            by_val = stripped[len('Goal confirmed by:'):].strip()
    if not values.get('Goal confirmed hash'):
        return 'STATE.md lacks Goal confirmed hash'
    if not values.get('Goal confirmed at'):
        return 'STATE.md lacks Goal confirmed at'
    goal_hash, plan_hash, locks_hash = _parse_confirmed_hashes(
        values.get('Goal confirmed hash'))
    if not goal_hash:
        return 'STATE.md lacks Goal confirmed hash'
    try:
        cur_goal = compute_goal_hash(job)
    except ValueError as exc:
        return f'goal drift: {exc}'
    if goal_hash != cur_goal:
        return ('goal hash mismatch (drift): owner goal/intent changed; owner '
                'must be asked to confirm the new goal (Muse runs confirm-goal)')
    # plan hash: if recorded, enforce it
    if plan_hash:
        try:
            cur_plan = compute_plan_hash(job)
        except ValueError as exc:
            return f'plan drift: {exc}'
        if plan_hash != cur_plan:
            return ('plan drift: PLAN changed after goal confirmation (scope/frozen/'
                    'gate/checks or other plan content). Muse must run confirm-goal '
                    'again; the owner is not asked unless the goal itself changed.')
    # WP-04: the confirmed state binds the locks registry hash; a change after
    # confirmation refuses without the owner's own words (legacy: no token, skip).
    if locks_hash:
        current_locks = _locks_hash()
        if locks_hash != current_locks and not _lock_change_approved(job):
            return LOCK_CHANGE_ERROR
    self_err = _self_confirm_error(job)
    if self_err:
        return self_err
    return None


def _refuse_goal(jobdir):
    err = goal_gate_error(jobdir)
    if err:
        print(f'GOAL GATE: {err}', file=sys.stderr)
    return err


def _predispatch_block(job, wp):
    # Fail closed: a broken predispatch gate refuses dispatch, never allows it.
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import predispatch
        decision, reasons, _fields = predispatch.check_and_log(Path(job), wp)
    except Exception as exc:
        print(f'PREDISPATCH BLOCK: gate error: {exc}', file=sys.stderr)
        return True
    if decision == 'BLOCK':
        print(f"PREDISPATCH BLOCK: {'; '.join(reasons)}", file=sys.stderr)
        return True
    return False


TICK_STALE_MINUTES = 30


def _tick_stale(job, now=None):
    """WP-07: is the five-minute tick stale? supervision_watch --tick
    rewrites <job>/tick.state on every run; content ts first, mtime fallback
    (the heartbeat freshness rule). No file: the tick never ran = stale."""
    path = Path(job) / 'tick.state'
    if not path.is_file():
        return True
    stamp = None
    try:
        data = json.loads(path.read_text(encoding='utf-8', errors='replace'))
        if isinstance(data, dict):
            stamp = data.get('ts')
    except (OSError, ValueError):
        stamp = None
    dt = heartbeat.stamp_time(stamp)
    if dt is None:
        dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    now = time.time() if now is None else now
    return (now - dt.timestamp()) / 60 > TICK_STALE_MINUTES


def _supervision_lost_line(job, rows):
    # Lost only when RUNNING work outlives the 30m STATE heartbeat AND the
    # five-minute tick is also stale (WP-07): a live tick keeps observing,
    # so waiting lanes are not lost while it runs.
    # One freshness rule with heartbeat.py: Updated stamp first, mtime fallback.
    if not any(r['status'] == 'RUNNING' for r in rows):
        return None
    state = Path(job) / 'STATE.md'
    if state.is_file():
        stamp, age_minutes = heartbeat.state_freshness(state)
        if age_minutes <= 30:
            return None
    if not _tick_stale(job):
        return None
    if not state.is_file():
        return 'SUPERVISION LOST: RUNNING work with heartbeat older than 30m (STATE missing)'
    return (f'SUPERVISION LOST: RUNNING work with heartbeat older than 30m '
            f'(STATE {stamp})')


F_CODE_RE = re.compile(r'\bF(?:[0-9]|1[0-9]|20)\b')


def _fcode_from(text):
    """First F0-F20 token in text, else F0 (unknown failure)."""
    m = F_CODE_RE.search(str(text or ''))
    return m.group(0) if m else 'F0'


def _write_failure_card(job, wp, title, detail):
    """Auto-write the Failure Card under <job>/rejected/ for a failed package."""
    import failure_card
    rdir = Path(job) / 'rejected'
    rdir.mkdir(parents=True, exist_ok=True)
    card = failure_card.render(
        title=title, failed=detail,
        now=('package is BLOCKED; only a recorded Muse decision '
             '(retry with changed ticket / reroute / stop) unblocks it'),
        help_text='see evidence/')
    (rdir / f'{wp}-failure-card.md').write_text(card, encoding='utf-8')


def _git_run(repo, *args, timeout=60):
    """Run git in a repo; return (rc, stdout.strip(), stderr.strip()).
    Never raises: a missing repo or broken ref is a failure code, not a crash."""
    try:
        proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True,
                              text=True, encoding='utf-8', errors='replace',
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 127, '', 'git could not run'
    return proc.returncode, (proc.stdout or '').strip(), (proc.stderr or '').strip()


def _verify_log_or_err(job):
    """Return None if log ok, else (exit_code, message) for tampered log."""
    ok, bad_line, msg = store.verify_detail(job)
    if ok:
        return None
    if bad_line is None:
        return 2, f'error: events log broken ({msg})'
    return 2, f'error: events log broken at line {bad_line} ({msg})'


def _refuse_tampered_log(job):
    err = _verify_log_or_err(job)
    if err:
        code, msg = err
        print(msg, file=sys.stderr)
        return code
    return None


def _dispatch_count(job, wp):
    """Attempts for wp from the log: dispatched events, minus usage hits
    (a cooling/usage interruption never counts as an attempt)."""
    try:
        return sum(1 for e in store.read_events(job)
                   if e.get('type') == 'dispatched' and e.get('wp') == wp
                   and not e.get('usage_hit'))
    except ValueError:
        return 0


def _overlay_log(row, job):
    """Overlay log-derived fields onto a board row (log is the source of truth)."""
    try:
        ok, _line, _msg = store.verify_detail(job)
        if not ok:
            # broken log: do not trust it (reconcile will flag; plan/transition refuse earlier)
            return row
        ls = _log_row_state(job, row['wp'])
        row['status'] = ls['status']
        row['attempt'] = ls['attempt']
        row['owner'] = ls['owner']
        row['note'] = ls['note']
    except Exception:
        # fall back to board row when log unreadable
        try:
            row['attempt'] = _dispatch_count(job, row['wp'])
        except Exception:
            pass
    return row


def _rows_for_decision(job, board_path):
    rows = parse_board(board_path)
    for r in rows:
        _overlay_log(r, job)
    return rows


def _git_cwd_info():
    """Best-effort git facts about the cwd: (toplevel, branch, head) or Nones.
    Dispatch happens from inside the package repo; accept later demands the
    real refs, so a missing repo here only means the event records nothing."""
    def _g(*args):
        try:
            proc = subprocess.run(['git', *args], capture_output=True, text=True,
                                  encoding='utf-8', errors='replace', timeout=15)
        except (OSError, subprocess.SubprocessError):
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None
    toplevel = _g('rev-parse', '--show-toplevel')
    if not toplevel:
        return None, None, None
    return toplevel, _g('rev-parse', '--abbrev-ref', 'HEAD'), _g('rev-parse', 'HEAD')


def _identity_fields(return_text):
    m = re.search(r'^Identity:\s*(.*)$', return_text, re.M)
    if not m:
        return {}
    return dict(re.findall(r'\b(branch|base|head)=(\S+)', m.group(1)))


def _events(jobdir):
    path = Path(jobdir) / 'events.jsonl'
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _last_event(job, etype, wp):
    """Last event of a type for a WP, or None. Assumes the log verifies."""
    found = None
    for record in _events(job):
        if record.get('type') == etype and record.get('wp') == wp:
            found = record
    return found


def _wp_status_from_log(job, wp):
    """Status from log: last status-bearing event, else TODO."""
    status = 'TODO'
    for e in _events(job):
        if e.get('wp') != wp:
            continue
        t = e.get('type')
        if t == 'dispatched':
            status = 'RUNNING'
        elif t == 'transition':
            st = str(e.get('status', '')).upper()
            if st in STATUSES:
                status = st
        elif t == 'accepted':
            status = 'DONE'
        elif t in ('escalated', 'attempt_exception'):
            status = 'BLOCKED'
        elif t == 'muse_decision':
            dec = _decision_word(e)
            if dec.startswith('stop'):
                status = 'STOPPED'
            elif dec.startswith(('retry', 'reroute')):
                status = 'TODO'
    return status


def _wp_owner_from_log(job, wp):
    owner = '-'
    for e in _events(job):
        if e.get('wp') != wp:
            continue
        t = e.get('type')
        if t == 'dispatched':
            owner = e.get('owner') or owner
        elif t == 'transition' and 'owner' in e:
            owner = e.get('owner') or '-'
    return owner


def _wp_note_from_log(job, wp):
    note = '-'
    for e in _events(job):
        if e.get('wp') != wp:
            continue
        t = e.get('type')
        if t == 'transition' and 'note' in e:
            note = e.get('note') or '-'
    return note


def _log_row_state(job, wp):
    return {
        'status': _wp_status_from_log(job, wp),
        'attempt': _dispatch_count(job, wp),
        'owner': _wp_owner_from_log(job, wp),
        'note': _wp_note_from_log(job, wp),
    }


# --- escalation: second failure -> escalated + BLOCKED, Muse decision unblocks ---
_BAD_CONFIRMER_RE = re.compile(r'orchestrator|builder|self[- ]confirm', re.I)


def _bad_confirmer(value):
    v = str(value or '').strip().lower()
    return bool(v and _BAD_CONFIRMER_RE.search(v))


def _is_failure_event(e):
    t = e.get('type')
    if t == 'rejected':
        return True
    return t == 'transition' and str(e.get('status', '')).upper() in ('BLOCKED', 'STOPPED')


def _decision_word(e):
    return str(e.get('decision', '') or '').strip().lower()


def _open_escalation(job, wp):
    """True while an `escalated` (or historic `attempt_exception`) event for wp
    has no Muse decision recorded after it."""
    open_esc = False
    for e in _events(job):
        if e.get('wp') != wp:
            continue
        t = e.get('type')
        if t in ('escalated', 'attempt_exception'):
            open_esc = True
        elif t == 'muse_decision':
            open_esc = False
    return open_esc


def _decisions_granted(job, wp):
    return sum(1 for e in _events(job)
               if e.get('type') == 'muse_decision' and e.get('wp') == wp
               and _decision_word(e).startswith(('retry', 'reroute')))


def _attempt_cap(job, wp):
    """2 attempts, plus 2 fresh ones per recorded retry/reroute Muse decision."""
    return 2 + 2 * _decisions_granted(job, wp)


def _maybe_escalate(job, wp):
    """Record one `escalated` event when failures since the last Muse
    decision reach 2. Caller holds the store lock."""
    if _open_escalation(job, wp):
        return
    failures = 0
    for e in _events(job):
        if e.get('wp') != wp:
            continue
        if e.get('type') == 'muse_decision':
            failures = 0
        elif _is_failure_event(e):
            failures += 1
    if failures >= 2:
        store.append(job, {'type': 'escalated', 'wp': wp, 'by': 'board',
                           'failures': failures, 'ts': now_iso()})


def _self_confirm_error(jobdir):
    """Reject a goal record claiming Muse confirmed it when the confirmer
    identity is orchestrator/builder (STATE by/at record lines)."""
    job = Path(jobdir)
    state = job / 'STATE.md'
    if state.is_file():
        for line in state.read_text(encoding='utf-8', errors='replace').splitlines():
            stripped = line.strip()
            for key in ('Goal confirmed by', 'Goal confirmed at'):
                if stripped.startswith(f'{key}:'):
                    value = stripped[len(key) + 1:].strip()
                    m = re.search(r'\bdeclared by\s+(\S+)', value)
                    if _bad_confirmer(m.group(1) if m else value):
                        return ('self-confirmation refused: goal confirmation '
                                'claims Muse but confirmer is orchestrator/builder '
                                '(only Muse confirms the goal)')
    return None


def _require_log_ok(job):
    ok, line_no, msg = store.verify_detail(job)
    if ok:
        return None
    if line_no is not None:
        return f'events log broken at line {line_no}: {msg} (events.jsonl:{line_no})'
    return f'events log broken: {msg}'


def _file_sha(path):
    """sha256 hex of a file, or '' when it is missing or unreadable."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ''


def _records_before(ticket_path, toplevel):
    """Records snapshot for the dispatched event (proof mode `Records: yes`),
    taken before the lane works: the Gate exit now (it must be red) and each
    May touch file's sha256 ('' when missing). An unknown Gate exit is None,
    which accept refuses (fail closed)."""
    import gate as gate_mod
    ticket = parse_ticket(ticket_path)
    root = Path(toplevel or '.')
    gate_exit = None
    if ticket['gate'].strip('`"\' '):
        try:
            gate_exit = gate_mod.run_gate(ticket['gate'], cwd=str(root), timeout=60)[0]
        except Exception:
            gate_exit = None
    return {'gate_exit': gate_exit,
            'files': {path: _file_sha(root / path) for path in ticket['may']}}


def _records_reasons(job, wp, repo, may, ticket_text, return_text, gate_cmd,
                     accepted, proof):
    """Records mode: the lane commits nothing; every May touch file is an
    untracked job record inside the job folder, changed since dispatch, and the
    Gate was red at dispatch and exits 0 now. At close-check `accepted` is the
    accepted event: each record's sha must still match what was accepted.
    Fills proof and returns the reasons (empty = proven)."""
    import gate as gate_mod
    import return_check
    reasons = []
    before = (_last_event(job, 'dispatched', wp) or {}).get('records_before')
    if not isinstance(before, dict):
        return ['records: no records snapshot recorded at dispatch']
    gate_before = before.get('gate_exit')
    proof['base_exit'] = gate_before
    if gate_before == 0:
        reasons.append('records: Gate was already green before dispatch (it must be red)')
    elif not isinstance(gate_before, int):
        reasons.append('records: no Gate result recorded at dispatch')
    files_before = before.get('files') or {}
    job_root = Path(job).resolve()
    shas = {}
    for path in may:
        target = Path(repo) / path
        if not target.is_file():
            reasons.append(f'records: {path} is missing')
        elif not target.resolve().is_relative_to(job_root):
            reasons.append(f'records: {path} lies outside the job folder')
        elif _git_run(repo, 'ls-files', '--error-unmatch', '--', path)[0] == 0:
            reasons.append(f'records: {path} is tracked by git (records stay untracked)')
        else:
            sha = _file_sha(target)
            if sha == files_before.get(path, ''):
                reasons.append(f'records: {path} unchanged since dispatch')
            elif accepted is not None and (accepted.get('records') or {}).get(path) != sha:
                reasons.append(f'records: {path} changed after accept '
                               '(sha differs from the accepted sha)')
            else:
                shas[path] = sha
    proof['records'] = shas
    proof['files'] = list(may)
    gate_now = None
    if not gate_cmd.strip('`"\' '):
        reasons.append('ticket has no Gate command')
    else:
        try:
            gate_now = gate_mod.run_gate(gate_cmd, cwd=str(repo), timeout=60)[0]
        except Exception:
            gate_now = None
        if gate_now != 0:
            reasons.append(f'GATE records: Gate exits {gate_now} now (it must exit 0)')
    proof['head_exit'] = gate_now
    verdict, rc_reasons = return_check.check(ticket_text, return_text, list(may), str(repo))
    if verdict != 'ACCEPT':
        detail = f': {"; ".join(rc_reasons)}' if rc_reasons else ''
        reasons.append(f'return_check {verdict}{detail}')
    return reasons


def _proof_reasons(job, wp, repo, branch, base, head, ticket_path, return_path,
                   ticket_hash=None, accepted=None):
    """Re-derive the mechanical proof for one package at refs base..head:
    both refs resolve and differ, head carries work commits beyond base
    (git cherry semantics — package branches were cherry-picked, so literal
    ancestry is not the test), every changed file is inside May touch, the
    changed files equal the Return's Files, the Return checks ACCEPT, and the
    Gate is red on base and green on head. A ticket whose header carries a
    `Work range:` or `Records: yes` line is proven by its own branch below
    (return_check.proof_mode). Returns (reasons, proof); empty reasons =
    proven. Never raises."""
    reasons = []
    proof = {'files': [], 'base_exit': None, 'head_exit': None, 'gate': ''}
    ticket_path, return_path = Path(ticket_path), Path(return_path)
    if not ticket_path.is_file():
        return ([f'ticket missing: {ticket_path.name}'], proof)
    if not return_path.is_file():
        return ([f'Return missing: {return_path.name}'], proof)
    ticket_text = ticket_path.read_text(encoding='utf-8', errors='replace')
    return_text = return_path.read_text(encoding='utf-8', errors='replace')
    if ticket_hash is not None:
        current = hashlib.sha256(ticket_path.read_bytes()).hexdigest()
        if current != ticket_hash:
            reasons.append('ticket hash differs from the accepted ticket hash')
    import return_check
    mode, value = return_check.proof_mode(ticket_text)
    if mode == 'error':
        return (reasons + [f'proof mode: {value}'], proof)
    may = parse_ticket(ticket_path)['may']
    rc, _out, err = _git_run(repo, 'rev-parse', '--git-dir')
    if rc != 0:
        return (reasons + [f'not a git repo (or repo gone): {repo}'], proof)
    if mode == 'records':
        gate_cmd = parse_ticket(ticket_path)['gate']
        proof['gate'] = gate_cmd
        return (reasons + _records_reasons(job, wp, repo, may, ticket_text,
                                           return_text, gate_cmd, accepted, proof),
                proof)
    tip = None
    if mode == 'range':
        if base != value[0]:
            return (reasons + [f'accepted base {base} differs from the Work '
                               f'range base {value[0]}'], proof)
        base, tip = value
        if base == tip:
            return (reasons + ['empty Work range: base == tip, no work is proven'],
                    proof)
    resolved = {}
    refs = [('base', base), ('head', head)] + ([('tip', tip)] if tip else [])
    for label, ref in refs:
        rc2, out2, _e2 = _git_run(repo, 'rev-parse', '--verify', f'{ref}^{{commit}}')
        if rc2 != 0:
            reasons.append(f'{label} ref does not resolve to a commit: {ref!r}')
        else:
            resolved[label] = out2
    if reasons:
        return (reasons, proof)
    base_full, head_full = resolved['base'], resolved['head']
    end, label = head_full, 'head'
    if tip:
        end, label = resolved['tip'], 'tip'
        proof['range_tip'] = end
        if _git_run(repo, 'merge-base', '--is-ancestor', base_full, end)[0] != 0:
            reasons.append('Work range base is not an ancestor of the Work range tip')
        if _git_run(repo, 'merge-base', '--is-ancestor', end, head_full)[0] != 0:
            reasons.append('Work range tip is not an ancestor of head '
                           '(the branch does not contain the range)')
        if reasons:
            return (reasons, proof)
    elif base_full == head_full:
        return (reasons + ['degenerate refs: base == head (no change proven)'],
                proof)
    rc3, out3, err3 = _git_run(repo, 'cherry', base_full, end)
    if rc3 != 0:
        reasons.append(f'git cherry failed: {err3}')
    elif not any(line.startswith('+') for line in out3.splitlines()):
        reasons.append(f'git cherry base {label} shows no work commits beyond base')
    rc4, out4, err4 = _git_run(repo, 'diff', '--no-renames', '--name-only',
                               base_full, end)
    if rc4 != 0:
        return (reasons + [f'git diff failed: {err4}'], proof)
    actual = [line for line in out4.splitlines() if line.strip()]
    proof['files'] = actual
    if tip and not actual:
        reasons.append('Work range changes no files')
    outside = sorted(f for f in actual if not any(overlaps(f, m) for m in may))
    if outside:
        reasons.append(f'SCOPE: files outside May touch: {", ".join(outside)}')
    import return_check
    import gate as gate_mod
    verdict, rc_reasons = return_check.check(ticket_text, return_text, actual,
                                             str(repo))
    if verdict != 'ACCEPT':
        detail = f': {"; ".join(rc_reasons)}' if rc_reasons else ''
        reasons.append(f'return_check {verdict}{detail}')
    # The Gate command may legitimately carry shell quotes (e.g. a quoted
    # interpreter path); pass it through verbatim — stripping quotes would
    # break the shell parsing red_green relies on.
    gate_cmd = parse_ticket(ticket_path)['gate']
    proof['gate'] = gate_cmd
    if not gate_cmd.strip('`"\' '):
        reasons.append('ticket has no Gate command')
    else:
        try:
            base_exit, head_exit, verdict_g = gate_mod.red_green(
                base_full, head_full, gate_cmd, repo=str(repo))
        except Exception as exc:
            base_exit = head_exit = None
            verdict_g = f'gate error: {exc}'
        proof['base_exit'], proof['head_exit'] = base_exit, head_exit
        if verdict_g != 'OK':
            reasons.append(f'GATE {verdict_g} (base exit={base_exit}, '
                           f'head exit={head_exit})')
    return (reasons, proof)


def _gsd_trace_missing_reason(job, wp, ticket_path):
    """WP-03: a builder-lane (canonical Rules) accept also requires the
    recorded GSD load trace under evidence/, not the gsd= declaration alone.
    Returns a reason string when the trace is missing or has no PROVEN
    line, else None. Non-builder lanes are owned by return_check."""
    try:
        text = Path(ticket_path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    from ticket_lint import canonical_rules, rules_block
    if rules_block(text) != canonical_rules():
        return None
    trace = Path(job) / 'evidence' / f'gsd-load-{wp}.txt'
    try:
        recorded = trace.read_text(encoding='utf-8', errors='replace')
    except OSError:
        recorded = ''
    if any(re.match(r'GSD PROVEN skill=\S+ path=\S+', line)
           for line in recorded.splitlines()):
        return None
    return (f'GSD session evidence missing: evidence/gsd-load-{wp}.txt '
            '(record the supervision_watch --skills GSD PROVEN line)')


def _accept_proof(job, wp, row, ticket_path, return_path):
    """Everything `accept` must prove before DONE. Returns
    (reasons, proof, refs); empty reasons = proven, refs = (repo, branch,
    base, head). Head comes from git (the dispatch branch), never the Return;
    the Return's Identity must agree with dispatch + git."""
    if row['status'] not in ('RUNNING', 'VERIFY'):
        return ([f"status {row['status']}: accept needs a dispatched package "
                 '(RUNNING) or one in VERIFY'], {}, ('', '', '', ''))
    ok, bad_line, msg = store.verify_detail(job)
    if not ok:
        detail = f' at line {bad_line}' if bad_line is not None else ''
        return ([f'events log broken{detail} ({msg})'], {}, ('', '', '', ''))
    dispatched = _last_event(job, 'dispatched', wp)
    if dispatched is None:
        return (['no dispatch event (run transition ... RUNNING first)'], {},
                ('', '', '', ''))
    repo = dispatched.get('repo') or ''
    branch = dispatched.get('branch') or ''
    base = dispatched.get('base') or ''
    if not (repo and branch and base):
        return (['dispatch event lacks repo/branch/base (dispatch from inside '
                 'the package repo)'], {}, (repo, branch, base, ''))
    rc, head, _err = _git_run(repo, 'rev-parse', '--verify', f'{branch}^{{commit}}')
    if rc != 0 or not head:
        return ([f'branch {branch!r} does not resolve in {repo!r}'], {},
                (repo, branch, base, ''))
    if not return_path.is_file():
        return ([f'Return missing: {return_path}'], {}, (repo, branch, base, head))
    ident = _identity_fields(return_path.read_text(encoding='utf-8',
                                                  errors='replace'))
    import return_check
    ticket_text = (ticket_path.read_text(encoding='utf-8', errors='replace')
                   if ticket_path.is_file() else '')
    mode, value = return_check.proof_mode(ticket_text)
    reasons = []
    want_ident = {'branch': branch, 'base': base, 'head': head}
    if mode == 'error':
        reasons.append(f'proof mode: {value}')
    elif mode in ('range', 'records'):
        if head != base:
            reasons.append(f'lane committed after dispatch: branch head {head} '
                           f'is not the dispatched base {base}')
        if mode == 'range':
            want_ident['base'] = value[0]
        else:
            want_ident['head'] = base
    for key in ('branch', 'base', 'head'):
        want = want_ident[key]
        if ident.get(key) != want:
            reasons.append(f'Return Identity {key}={ident.get(key)!r} does not '
                           f'match {key}={want!r} from dispatch+git')
    if not ticket_path.is_file():
        reasons.append(f'ticket missing: {ticket_path}')
    elif dispatched.get('ticket'):
        current = hashlib.sha256(ticket_path.read_bytes()).hexdigest()
        if current != dispatched['ticket']:
            reasons.append('ticket hash differs from the dispatch-time ticket '
                           'hash (ticket amended after dispatch)')
    if ticket_path.is_file():
        gsd_reason = _gsd_trace_missing_reason(job, wp, ticket_path)
        if gsd_reason:
            reasons.append(gsd_reason)
    if reasons:
        return (reasons, {}, (repo, branch, base, head))
    proof_base = value[0] if mode == 'range' else base
    proof_reasons, proof = _proof_reasons(job, wp, repo, branch, proof_base, head,
                                          ticket_path, return_path)
    return (proof_reasons, proof, (repo, branch, proof_base, head))


def cmd_accept(args):
    """The only path to DONE: prove one package mechanically, then close it."""
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    tamper = _refuse_tampered_log(job)
    if tamper:
        return tamper
    if _refuse_goal(job):
        return 2
    wp = args.wp
    rows = _rows_for_decision(job, board_path)
    row = next((r for r in rows if r['wp'] == wp), None)
    if row is None:
        print(f'error: unknown WP: {wp}', file=sys.stderr)
        return 2
    ticket_path = job / 'tickets' / f'{wp}.md'
    return_path = job / 'returns' / f'{wp}.md'
    with store.lock(job):
        tamper = _refuse_tampered_log(job)
        if tamper:
            return tamper
        reasons, proof, refs = _accept_proof(job, wp, row, ticket_path, return_path)
        if reasons:
            fcode = _fcode_from('; '.join(reasons))
            try:
                store.append(job, {'type': 'rejected', 'wp': wp,
                                   'reasons': reasons, 'fcode': fcode,
                                   'ts': now_iso()})
            except (OSError, TimeoutError) as exc:
                print(f'warning: cannot record rejected event: {exc}',
                      file=sys.stderr)
            try:
                _maybe_escalate(job, wp)
            except (OSError, TimeoutError) as exc:
                print(f'warning: cannot record escalated event: {exc}',
                      file=sys.stderr)
            try:
                _write_failure_card(job, wp, f'{wp} rejected',
                                    f'{fcode}: {"; ".join(reasons)}')
            except OSError as exc:
                print(f'warning: cannot write failure card: {exc}',
                      file=sys.stderr)
            print('REJECT')
            for reason in reasons:
                print(f'- {reason}', file=sys.stderr)
            return 1
        repo, branch, base, head = refs
        accepted = {'type': 'accepted', 'wp': wp, 'repo': repo,
                    'branch': branch, 'base': base, 'head': head,
                    'ticket': hashlib.sha256(ticket_path.read_bytes()).hexdigest(),
                    'files': proof['files'], 'base_exit': proof['base_exit'],
                    'head_exit': proof['head_exit'], 'ts': now_iso()}
        accepted.update({key: proof[key] for key in ('range_tip', 'records')
                         if key in proof})
        store.append(job, accepted)
        evidence = job / 'evidence'
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / f'{wp}-gate.txt').write_text(
            f'repo: {repo}\nbranch: {branch}\nbase: {base}\nhead: {head}\n'
            f'gate: {proof["gate"]}\nbase exit={proof["base_exit"]}\n'
            f'head exit={proof["head_exit"]}\nRED-GREEN: OK\n'
            f'files: {", ".join(proof["files"])}\naccepted: {now_iso()}\n',
            encoding='utf-8')
        import evidence_card
        try:
            card = evidence_card.render(
                return_path.read_text(encoding='utf-8', errors='replace'),
                ticket_path.read_text(encoding='utf-8', errors='replace'))
            (evidence / f'{wp}-evidence-card.md').write_text(card,
                                                             encoding='utf-8')
        except (OSError, ValueError) as exc:
            print(f'warning: cannot write evidence card: {exc}',
                  file=sys.stderr)
        row['status'] = 'DONE'
        row['updated'] = now_iso()
        write_board(board_path, rows)
    print('ACCEPT')
    print(format_row(row))
    return 0


def cmd_confirm_goal(args):
    job = Path(args.jobdir)
    err = _goal_precheck_error(job)
    if err:
        print(f'GOAL GATE: {err}', file=sys.stderr)
        return 2
    # WP-04: a locks.md change since the recorded confirmation refuses unless
    # the owner's words approve it (legacy STATE without a locks token: skip).
    recorded_locks = _recorded_locks_hash(job)
    current_locks = _locks_hash()
    if recorded_locks and recorded_locks != current_locks \
            and not _lock_change_approved(job):
        print(f'GOAL GATE: {LOCK_CHANGE_ERROR}', file=sys.stderr)
        return 2
    goal_digest = compute_goal_hash(job)
    plan_digest = compute_plan_hash(job)
    by = str(getattr(args, 'by', None) or 'muse').strip() or 'muse'
    if _bad_confirmer(by):
        print('GOAL GATE: self-confirmation refused: only Muse confirms the '
              'goal (confirmer is orchestrator/builder)', file=sys.stderr)
        return 2
    hash_line = (f'Goal confirmed hash: goal={goal_digest} plan={plan_digest} '
                 f'locks={current_locks}')
    at_line = f'Goal confirmed at: {now_iso()} declared by {by}'
    # keep legacy by-line for backward readers, but default stays muse
    by_line = f'Goal confirmed by: {by}'
    state = job / 'STATE.md'
    if state.is_file():
        out, seen_hash, seen_at, seen_by = [], False, False, False
        for line in state.read_text(encoding='utf-8', errors='replace').splitlines():
            stripped = line.strip()
            if stripped.startswith('Goal confirmed hash:'):
                if not seen_hash:
                    out.append(hash_line)
                    seen_hash = True
                continue
            if stripped.startswith('Goal confirmed at:'):
                if not seen_at:
                    out.append(at_line)
                    seen_at = True
                continue
            if stripped.startswith('Goal confirmed by:'):
                if not seen_by:
                    out.append(by_line)
                    seen_by = True
                continue
            out.append(line)
        if not seen_hash:
            out.append(hash_line)
        if not seen_at:
            out.append(at_line)
        if not seen_by:
            out.append(by_line)
        state.write_text('\n'.join(out) + '\n', encoding='utf-8')
    else:
        state.write_text(f'# STATE\n{hash_line}\n{at_line}\n{by_line}\n', encoding='utf-8')
    print(f'GOAL CONFIRMED goal={goal_digest[:12]} plan={plan_digest[:12]}')
    return 0


def cmd_restart(args):
    """WP-08: record one Muse restart for a stuck lane (no automatic retry)."""
    job = Path(args.jobdir)
    wp = args.wp
    by = str(getattr(args, 'by', None) or 'muse').strip() or 'muse'
    ev = {
        'type': 'restart', 'wp': wp, 'by': by,
        'mode': 'restart', 'ts': now_iso(),
        'note': 't3_thread_send mode restart (one restart only)',
    }
    with store.lock(job):
        store.append(job, ev)
    print(f'RESTART {wp} by={by} mode=restart')
    return 0


def cmd_muse_decision(args):
    """Record Muse's decision on an escalated package; this unblocks it."""
    job = Path(args.jobdir)
    wp = args.wp
    by = str(getattr(args, 'by', None) or 'muse').strip().lower() or 'muse'
    if by != 'muse':
        print('error: muse-decision must be recorded by muse', file=sys.stderr)
        return 2
    decision = str(args.decision or '').strip().lower()
    if decision not in ('retry', 'reroute', 'stop'):
        print('error: --decision must be retry, reroute or stop', file=sys.stderr)
        return 2
    with store.lock(job):
        if not _open_escalation(job, wp):
            print(f'error: {wp} has no open escalation', file=sys.stderr)
            return 2
        store.append(job, {'type': 'muse_decision', 'wp': wp, 'by': 'muse',
                           'decision': decision, 'ts': now_iso()})
    print(f'MUSE DECISION {wp} {decision} by=muse')
    return 0


def cmd_approve(args):
    job = Path(args.jobdir)
    wp = args.wp
    model = args.model
    scope = args.scope
    words = args.words
    if not model or not str(model).strip():
        print('error: --model required', file=sys.stderr)
        return 2
    if not words or not str(words).strip():
        print('error: --words required', file=sys.stderr)
        return 2
    by = str(getattr(args, 'by', None) or 'muse').strip() or 'muse'
    if _bad_confirmer(by):
        print('error: self-confirmation refused: approval confirmer is '
              'orchestrator/builder', file=sys.stderr)
        return 2
    ticket_path = job / 'tickets' / f'{wp}.md'
    if not ticket_path.is_file():
        print(f'error: ticket missing: {ticket_path}', file=sys.stderr)
        return 2
    ticket_hash = hashlib.sha256(ticket_path.read_bytes()).hexdigest()
    ev = {
        'type': 'approve',
        'wp': wp,
        'by': by,
        'model': model,
        'scope': scope if scope is not None else wp,
        'words': words,
        'ticket': ticket_hash,
        'ts': now_iso(),
    }
    with store.lock(job):
        store.append(job, ev)
    print(f'APPROVED {wp} model={model} scope={ev["scope"]}')
    return 0


def cmd_status(args):
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    tamper = _refuse_tampered_log(job)
    if tamper:
        return tamper
    rows = _rows_for_decision(job, board_path)
    for r in rows:
        print(format_row(r))
    try:
        for ev in store.read_events(job):
            if ev.get('type') == 'approve':
                print(
                    f"APPROVE {ev.get('wp','-')} model={ev.get('model','-')} "
                    f"scope={ev.get('scope','-')} words={ev.get('words','-')}")
    except ValueError:
        pass
    lost = _supervision_lost_line(job, rows)
    if lost:
        print(lost)
        return 3
    return 0


def cmd_init(args):
    job = Path(args.jobdir)
    if getattr(args, 'plan', None):
        plan_path = Path(args.plan)
        if not plan_path.is_file():
            print(f'error: plan missing: {plan_path}', file=sys.stderr)
            return 2
        if _refuse_goal(job):
            return 2
        plan = parse_plan(plan_path)
        flags = plan_lint(plan, parse_frozen(args.frozen))
        if flags:
            for f in flags:
                print(f)
            return 1
        wps = plan['wps']
        waves, _cycles = compute_waves(wps)
        conflicts = compute_conflicts(wps)
        tickets, dup_flags = parse_tickets(job)
        job.mkdir(parents=True, exist_ok=True)
        now = now_iso()
        rows = [{
            'wp': wp, 'status': 'TODO', 'ticket': ticket_state(wp, tickets, plan),
            'wave': str(waves[wp]) if waves[wp] is not None else '-',
            'depends': list(wps[wp]['depends']), 'conflicts': conflicts[wp],
            'owner': '-', 'attempt': 0, 'updated': now, 'note': '-',
        } for wp in sorted(wps)]
        write_board(job / 'BOARD.md', rows)
        for f in dup_flags:
            print(f)
        return 1 if dup_flags else 0
    tdir = job / 'tickets'
    if not tdir.is_dir():
        print(f'error: tickets directory missing: {tdir}', file=sys.stderr)
        return 2
    if not sorted(tdir.glob('*.md')):
        print(f'error: no tickets in: {tdir}', file=sys.stderr)
        return 2
    plan = load_plan(job)
    tickets, flags = parse_tickets(job)
    frozen = parse_frozen(args.frozen)
    waves, cycles = compute_waves(tickets)
    conflicts = compute_conflicts(tickets)
    for wp in sorted(tickets):
        if not tickets[wp]['may']:
            flags.append(f'FLAG {wp}: missing May touch')
        if not tickets[wp]['gate'].strip('`"\' '):
            flags.append(f'FLAG {wp}: missing Gate')
    flags.extend(frozen_flags(tickets, frozen))
    flags.extend(wave_flags(tickets, waves, cycles))
    now = now_iso()
    rows = [{
        'wp': wp, 'status': 'TODO', 'ticket': ticket_state(wp, tickets, plan),
        'wave': str(waves[wp]) if waves[wp] is not None else '-',
        'depends': list(tickets[wp]['depends']), 'conflicts': conflicts[wp],
        'owner': '-', 'attempt': 0, 'updated': now, 'note': '-',
    } for wp in sorted(tickets)]
    write_board(job / 'BOARD.md', rows)
    for f in flags:
        print(f)
    return 1 if flags else 0


def cmd_report(args):
    """One line per WP from the hash-chained ledger: status, model, attempts,
    failures (F-codes), duration span and cost. Duration and cost are not
    measured; the line only claims what the events log proves."""
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    tamper = _refuse_tampered_log(job)
    if tamper:
        return tamper
    by_wp = {}
    for e in _events(job):
        wp = e.get('wp')
        if wp:
            by_wp.setdefault(wp, []).append(e)
    lines, proven = [], []
    for r in parse_board(board_path):
        wp = r['wp']
        status, model, attempts = 'TODO', '-', 0
        failures, stamps = [], []
        for e in by_wp.get(wp, []):
            t = e.get('type')
            if t == 'dispatched':
                status = 'RUNNING'
                attempts += 1
                if e.get('model'):
                    model = str(e['model'])
            elif t == 'transition':
                st = str(e.get('status', '')).upper()
                if st in STATUSES:
                    status = st
                if e.get('fcode'):
                    failures.append(str(e['fcode']))
            elif t == 'rejected':
                if e.get('fcode'):
                    failures.append(str(e['fcode']))
            elif t == 'accepted':
                status = 'DONE'
            if e.get('ts'):
                stamps.append(str(e['ts']))
        uniq = []
        for f in failures:
            if f not in uniq:
                uniq.append(f)
        duration = 'not measured'
        if len(stamps) >= 2 and stamps[0] != stamps[-1]:
            duration = f'{stamps[0]}..{stamps[-1]}'
        proven.append(status == 'DONE')
        lines.append(f'{wp} status={status} model={model} attempts={attempts} '
                     f'failures={",".join(uniq) if uniq else "-"} '
                     f'duration={duration} cost=not measured')
    asked = []
    intent = job / 'INTENT.md'
    if intent.is_file():
        asked = re.findall(r'^\s*(?:[-*]\s*)?R\d+[:.)]\s*(.+?)\s*$',
                           intent.read_text(encoding='utf-8', errors='replace'), re.M)
    n = len(proven)
    pkg = [f'- package {i} of {n}' for i in range(1, n + 1)]
    print('What was asked')
    print('\n'.join(f'- {t}' for t in asked) or '- not recorded')
    print('What is proven')
    print('\n'.join(p for p, ok in zip(pkg, proven) if ok) or '- nothing yet')
    print('What is pending')
    print('\n'.join(p for p, ok in zip(pkg, proven) if not ok) or '- nothing')
    print('Technical detail for the record:')
    if lines:
        print('\n'.join(lines))
    return 0


# --- close-check: archive, delete only what this job opened, scan leftovers ---
# Machine-facing parts are env seams (like the T3 opener) so tests and
# offline runs never touch the real T3, git remotes or Task Scheduler:
#   FACTORY_T3_LIST_FILE | FACTORY_T3_LIST_CMD  live T3 thread ids (JSON)
#   FACTORY_T3_DELETE_CMD                       delete one thread (id appended)
# A command seam is a JSON list (["python", "x.py"]) or a shlex string.

def _seam_run(env_name, extra=()):
    raw = os.environ.get(env_name, '').strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        cmd = [str(x) for x in parsed] if isinstance(parsed, list) else None
    except ValueError:
        cmd = None
    if cmd is None:
        import shlex
        cmd = shlex.split(raw)
    try:
        return subprocess.run(cmd + list(extra), capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None


def _live_threads():
    """Set of live T3 thread ids, or None when no list is configured/readable."""
    path = os.environ.get('FACTORY_T3_LIST_FILE', '').strip()
    try:
        if path:
            text = Path(path).read_text(encoding='utf-8')
        else:
            proc = _seam_run('FACTORY_T3_LIST_CMD')
            if proc is None or proc.returncode != 0:
                return None
            text = proc.stdout
        data = json.loads(text)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        data = data.get('threads') or []
    ids = set()
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict):
            item = item.get('threadId') or item.get('thread_id') or item.get('id')
        if item:
            ids.add(str(item))
    return ids


def _opened_by_job(job):
    """What the door opened for this job: (thread ids, {worktree: main repo},
    {branch: (main repo, dispatch base)}). Only `dispatched` events that carry
    a worktree/thread count; hand-made branches are never touched."""
    threads, worktrees, branches = [], {}, {}
    for e in _events(job):
        if e.get('type') == 'archived' and e.get('branch') in branches:
            if not branches[e['branch']][0]:
                branches[e['branch']] = (e.get('main_repo') or '',
                                         branches[e['branch']][1])
        if e.get('type') != 'dispatched':
            continue
        if e.get('thread_id') and str(e['thread_id']) not in threads:
            threads.append(str(e['thread_id']))
        wt = e.get('worktree')
        if not wt:
            continue
        main = _main_repo(wt, e.get('main_repo') or '')
        worktrees[str(wt)] = main
        if e.get('branch'):
            branches[str(e['branch'])] = (main, e.get('base') or '')
    return threads, worktrees, branches


def _main_repo(worktree, recorded=''):
    if recorded and Path(recorded).is_dir():
        return str(recorded)
    rc, out, _err = _git_run(worktree, 'rev-parse', '--git-common-dir')
    if rc == 0 and out:
        common = Path(out)
        common = common if common.is_absolute() else Path(worktree) / common
        return str(common.resolve().parent)
    return ''


def _branch_exists(main, branch):
    return bool(main) and _git_run(main, 'rev-parse', '--verify', '--quiet',
                                   f'refs/heads/{branch}')[0] == 0


def _branch_protected(main, branch):
    if branch in ('main', 'master'):
        return True
    rc, out, _err = _git_run(main, 'symbolic-ref', '--short', 'HEAD')
    return rc == 0 and out == branch


def _archive_branches(job, branches):
    """git bundle per branch with work beyond its dispatch base. Returns
    (archived branch set, FLAG lines for failed archives)."""
    done, flags = set(), []
    adir = Path(job) / 'archive'
    for branch, (main, base) in branches.items():
        if not _branch_exists(main, branch) or _branch_protected(main, branch):
            continue
        rc, count, _err = _git_run(main, 'rev-list', '--count',
                                   f'{base}..{branch}' if base else branch)
        if rc == 0 and count == '0':
            done.add(branch)  # no work beyond base: nothing to archive
            continue
        adir.mkdir(parents=True, exist_ok=True)
        bundle = adir / (re.sub(r'[^A-Za-z0-9._-]+', '-', branch) + '.bundle')
        rc, _out, err = _git_run(main, 'bundle', 'create', str(bundle), branch)
        if rc == 0:
            rc, _out, err = _git_run(main, 'bundle', 'verify', str(bundle))
        if rc != 0:
            flags.append(f'FLAG archive failed for branch {branch}: {err}')
            continue
        store.append(job, {'type': 'archived', 'branch': branch,
                           'main_repo': main, 'bundle': str(bundle),
                           'ts': now_iso()})
        done.add(branch)
    return done, flags


def _remove_worktree(path, main):
    """Remove one registered, clean-of-tracked-changes worktree; never the main
    checkout or the shell's own cwd. Untracked files (returns/, GATES.md) go
    with it: the branch is already archived."""
    wt = Path(path)
    if not wt.exists() or not main:
        return
    resolved = wt.resolve()
    if resolved == Path(main).resolve():
        return
    try:
        if resolved == Path.cwd().resolve() or resolved in Path.cwd().resolve().parents:
            return
    except OSError:
        return
    rc, out, _err = _git_run(main, 'worktree', 'list', '--porcelain')
    registered = {Path(line[9:]).resolve() for line in out.splitlines()
                  if line.startswith('worktree ')} if rc == 0 else set()
    if resolved not in registered:
        return
    rc, out, _err = _git_run(wt, 'status', '--porcelain', '--untracked-files=no')
    if rc != 0 or out:
        return
    _git_run(main, 'worktree', 'remove', '--force', str(wt))


def _close_cleanup(job):
    """Archive this job's branches to git bundles, then delete only the
    threads, worktrees and branches the door opened for it. Returns FLAG lines
    for failed archives; anything that survives is reported by
    _leftover_flags, so a failed delete can never read as clean."""
    threads, worktrees, branches = _opened_by_job(job)
    archived, flags = _archive_branches(job, branches)
    live = _live_threads()
    if live is not None:
        for thread in threads:
            if thread in live:
                _seam_run('FACTORY_T3_DELETE_CMD', [thread])
    for path, main in worktrees.items():
        _remove_worktree(path, main)
    for branch, (main, _base) in branches.items():
        if (branch in archived and _branch_exists(main, branch)
                and not _branch_protected(main, branch)):
            _git_run(main, 'branch', '-D', branch)
    return flags


def _job_tasks(job):
    """Names of Task Scheduler tasks whose command points at this job folder
    (the 5-minute tick). Read-only; the task is deleted by Muse, close-check
    only verifies it is gone. Seams: FACTORY_SCHED_LIST_FILE / _LIST_CMD hold
    `schtasks /query /fo CSV /v /nh` output (locale-free column positions:
    1 = TaskName, 8 = Task To Run). Without a seam the real scheduler is asked
    only on Windows and only for a job that ever had a tick (tick.state)."""
    path = os.environ.get('FACTORY_SCHED_LIST_FILE', '').strip()
    try:
        if path:
            text = Path(path).read_text(encoding='utf-8', errors='replace')
        elif os.environ.get('FACTORY_SCHED_LIST_CMD', '').strip():
            proc = _seam_run('FACTORY_SCHED_LIST_CMD')
            text = proc.stdout if proc is not None and proc.returncode == 0 else ''
        elif sys.platform == 'win32' and (Path(job) / 'tick.state').is_file():
            text = subprocess.run(['schtasks', '/query', '/fo', 'CSV', '/v', '/nh'],
                                  capture_output=True, text=True, errors='replace',
                                  timeout=60).stdout
        else:
            return []
    except (OSError, subprocess.SubprocessError):
        return []
    here = re.escape(str(Path(job).resolve()).replace('\\', '/').lower())
    names = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) > 8 and re.search(
                here + r'(?![\w.-])', row[8].replace('\\', '/').lower()):
            names.append(row[1].lstrip('\\'))
    return names


def _leftover_flags(job):
    """FLAG lines for everything this job opened that still exists."""
    threads, worktrees, branches = _opened_by_job(job)
    flags = [f'FLAG leftover task {name}' for name in _job_tasks(job)]
    live = _live_threads()
    for thread in threads:
        if live is None:
            flags.append(f'FLAG leftover thread {thread} (cannot verify: no T3 '
                         'thread list; set FACTORY_T3_LIST_FILE or '
                         'FACTORY_T3_LIST_CMD)')
        elif thread in live:
            flags.append(f'FLAG leftover thread {thread}')
    for path in worktrees:
        if Path(path).exists():
            flags.append(f'FLAG leftover worktree {path}')
    for branch, (main, _base) in branches.items():
        if _branch_exists(main, branch) and not _branch_protected(main, branch):
            flags.append(f'FLAG leftover branch {branch}')
    return flags


def _rmtree(path):
    def fix(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    try:
        shutil.rmtree(path, onexc=fix)
    except TypeError:  # Python < 3.12
        shutil.rmtree(path, onerror=fix)


def _proof_repo(job, ev, scratch):
    """Repo to re-prove an accepted package in. When the lane worktree was
    deleted by an earlier close-check, re-prove from the archived bundle
    (cloned into a scratch dir) so a second close-check still exits 0."""
    repo = ev.get('repo') or ''
    if _git_run(repo, 'rev-parse', '--git-dir')[0] == 0:
        return repo
    for e in reversed(_events(job)):
        if e.get('type') == 'archived' and e.get('branch') == ev.get('branch'):
            bundle = e.get('bundle') or ''
            if bundle and Path(bundle).is_file():
                target = tempfile.mkdtemp(prefix='close-proof-')
                scratch.append(target)
                if (_git_run(target, 'clone', '-q', bundle, '.')[0] == 0
                        and _git_run(target, 'checkout', '-q', '--detach',
                                     ev.get('head') or 'HEAD')[0] == 0):
                    return target
            break
    # No bundle (a lane that committed nothing leaves none): the git repository
    # that holds the job folder, checked out at the accepted head in a scratch
    # clone (its working tree must hold the claimed files), but only if both
    # accepted refs resolve there.
    rc, root, _err = _git_run(job, 'rev-parse', '--show-toplevel')
    if rc == 0 and all(ref and _git_run(root, 'rev-parse', '--verify', f'{ref}^{{commit}}')[0] == 0
                       for ref in (ev.get('base'), ev.get('head'))):
        target = tempfile.mkdtemp(prefix='close-proof-')
        scratch.append(target)
        if (_git_run(target, 'clone', '-q', root, '.')[0] == 0
                and _git_run(target, 'checkout', '-q', '--detach', ev['head'])[0] == 0):
            return target
    return repo


PLAN_TEMPLATE = (Path(__file__).resolve().parent.parent / 'optional' / 'pi'
                 / 'templates' / 'plan-mode-fable.md')


def cmd_plan_proof(args):
    """Prove the PLAN was written through the plan template.

    --record (right after the plan call): the prompt must contain the template
    text; one hash-chained `plan_call` event keeps template/prompt/plan hashes
    and the plan thread. Without --record: the template file and PLAN.md must
    still hash as recorded. Exit 0 PLAN-CALL PROVEN; 1 MISMATCH; 2 error."""
    job = Path(args.jobdir)
    template = Path(args.template) if args.template else PLAN_TEMPLATE
    plan = job / 'PLAN.md'
    for path in (template, plan):
        if not path.is_file():
            print(f'error: missing: {path}', file=sys.stderr)
            return 2
    tamper = _refuse_tampered_log(job)
    if tamper:
        return tamper
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    now = {'template': sha(template), 'plan': sha(plan)}
    if args.prompt:
        if not Path(args.prompt).is_file():
            print(f'error: missing: {args.prompt}', file=sys.stderr)
            return 2
        now['prompt'] = sha(args.prompt)
    if args.record:
        if not (args.prompt and args.thread):
            print('error: --record needs --prompt and --thread', file=sys.stderr)
            return 2
        if (template.read_text(encoding='utf-8', errors='replace')
                not in Path(args.prompt).read_text(encoding='utf-8', errors='replace')):
            print('MISMATCH prompt does not contain the template text')
            return 1
        store.append(job, {'type': 'plan_call', 'template': now['template'],
                           'prompt': now['prompt'], 'plan': now['plan'],
                           'thread_id': args.thread, 'ts': now_iso()})
        print(f"PLAN-CALL RECORDED template={now['template'][:12]} "
              f"prompt={now['prompt'][:12]} plan={now['plan'][:12]} "
              f'thread={args.thread}')
        return 0
    events = [e for e in _events(job) if e.get('type') == 'plan_call']
    if not events:
        print('error: no plan call recorded (run plan-proof --record)',
              file=sys.stderr)
        return 2
    rec = events[-1]
    bad = [f'{k} recorded={str(rec.get(k))[:12]} now={v[:12]}'
           for k, v in now.items() if rec.get(k) != v]
    if bad:
        print('MISMATCH ' + '; '.join(bad))
        return 1
    print(f"PLAN-CALL PROVEN template={rec['template'][:12]} "
          f"prompt={rec['prompt'][:12]} plan={rec['plan'][:12]} "
          f"thread={rec.get('thread_id')}")
    return 0


def cmd_reconcile(args):
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    with store.lock(job):
        return _reconcile_locked(args, job, board_path)


def _reconcile_locked(args, job, board_path):
    rows = parse_board(board_path)
    # Overlay log-derived attempts (log is source of truth).
    for r in rows:
        _overlay_log(r, job)
    lost_line = _supervision_lost_line(job, rows)
    tickets, flags = parse_tickets(job)
    plan = load_plan(job)
    cli_frozen = parse_frozen(args.frozen)
    source = {}
    if plan:
        source.update(plan['wps'])
    source.update(tickets)
    waves, cycles = compute_waves(source)
    conflicts = compute_conflicts(source)
    flags.extend(frozen_flags(source, cli_frozen))
    flags.extend(wave_flags(source, waves, cycles))
    # A VERIFIED line in STATE.md no longer closes anything (bypass B1):
    # DONE comes only from `accept` and its hash-chained accepted event.
    now = now_iso()
    existing = {r['wp'] for r in rows}
    for r in rows:
        wp = r['wp']
        before = (r['status'], r['wave'], tuple(r['depends']), tuple(r['conflicts']))
        if wp in source and r['status'] not in ('RUNNING', 'VERIFY', 'DONE'):
            r['wave'] = str(waves[wp]) if waves[wp] is not None else '-'
            r['depends'] = list(source[wp]['depends'])
            r['conflicts'] = list(conflicts[wp])
        elif wp not in source:
            flags.append(f'FLAG {wp}: missing ticket')
            r['wave'] = '-'
        r['ticket'] = ticket_state(wp, tickets, plan)
        if r['status'] == 'RUNNING' and (job / 'returns' / f'{wp}.md').is_file():
            r['status'] = 'VERIFY'
            try:
                store.append(job, {'type': 'transition', 'wp': wp, 'status': 'VERIFY',
                                   'owner': r.get('owner', '-'), 'note': 'return present',
                                   'ts': now})
            except Exception:
                pass
        if lost_line and r['status'] == 'RUNNING':
            # freeing the row releases its locks; attempts are dispatch-counted
            r.update(status='TODO', owner='-', note='supervision lost',
                     updated=now)
            r['attempt'] = _dispatch_count(job, wp)
            try:
                store.append(job, {'type': 'transition', 'wp': wp, 'status': 'TODO',
                                   'owner': '-', 'note': 'supervision lost',
                                   'ts': now})
            except Exception:
                pass
        after = (r['status'], r['wave'], tuple(r['depends']), tuple(r['conflicts']))
        if after != before:
            r['updated'] = now
        # always keep attempt from log
        r['attempt'] = _dispatch_count(job, wp)
    for wp in sorted(source):
        if wp in existing:
            continue
        src = source[wp]
        rows.append({
            'wp': wp, 'status': 'TODO',
            'ticket': ticket_state(wp, tickets, plan),
            'wave': str(waves[wp]) if waves[wp] is not None else '-',
            'depends': list(src['depends']), 'conflicts': conflicts[wp],
            'owner': '-', 'attempt': 0, 'updated': now, 'note': '-',
        })
    now_dt = datetime.now(timezone.utc)
    for r in rows:
        if r['status'] != 'RUNNING':
            continue
        ts = parse_time(r['updated'])
        if ts is not None and (now_dt - ts).total_seconds() > args.stale_minutes * 60:
            flags.append(f"FLAG {r['wp']}: stale RUNNING since {r['updated']} (>{args.stale_minutes}m)")
    rows.sort(key=lambda r: r['wp'])
    by_wp = {r['wp']: r for r in rows}
    extra_wps = []
    if plan:
        for wp in sorted(tickets):
            if wp not in plan['wps']:
                extra_wps.append(wp)
                flags.append(f'FLAG {wp}: extra ticket not in PLAN')
    split_pending = stale_todo = False
    for r in rows:
        wp = r['wp']
        if r.get('ticket') == 'STALE' and r['status'] in ('TODO', 'RUNNING', 'VERIFY'):
            if r['status'] == 'TODO':
                stale_todo = True
            flags.append(f'FLAG {wp}: stale ticket (Ticket STALE)')
        elif r.get('ticket') == 'STALE' and r['status'] == 'DONE':
            flags.append(f'FLAG {wp}: stale ticket on DONE WP (Ticket STALE)')
        if plan and r['status'] == 'TODO' and r.get('ticket') == 'MISSING':
            if all(d in by_wp and by_wp[d]['status'] == 'DONE' for d in r['depends']):
                split_pending = True
                flags.append(f'FLAG {wp}: split-pending: missing ticket (Ticket MISSING)')
    write_board(board_path, rows)
    cannot_close = False
    if getattr(args, 'close_check', False):
        not_done = [r for r in rows if r['status'] != 'DONE']
        bad_ticket = bool(plan) and any(r.get('ticket') != 'LINTED' for r in rows)
        if not_done or split_pending or extra_wps or stale_todo or bad_ticket:
            cannot_close = True
            for r in not_done:
                flags.append(f"FLAG {r['wp']}: not DONE ({r['status']})")
        self_err = _self_confirm_error(job)
        if self_err:
            cannot_close = True
            flags.append(f'FLAG goal confirmation: {self_err}')
        for wp in sorted({e.get('wp') for e in _events(job) if e.get('wp')}):
            if _open_escalation(job, wp):
                cannot_close = True
                flags.append(f'FLAG {wp}: escalated without a Muse decision')
        # The log is not trusted (bypass B9): every DONE row is re-proven at
        # its accepted refs — refs, ticket hash, scope, Return — and every
        # Gate re-runs at the final head. A forged accepted event without
        # real work fails here.
        if not store.verify(job):
            cannot_close = True
            flags.append('FLAG events log broken (events.jsonl chain invalid)')
        scratch = []
        try:
            for r in rows:
                if r['status'] != 'DONE':
                    continue
                ev = _last_event(job, 'accepted', r['wp'])
                if ev is None:
                    cannot_close = True
                    flags.append(f"FLAG {r['wp']}: DONE without an accepted event")
                    continue
                reasons, _proof = _proof_reasons(
                    job, r['wp'], _proof_repo(job, ev, scratch),
                    ev.get('branch') or '',
                    ev.get('base') or '', ev.get('head') or '',
                    job / 'tickets' / f"{r['wp']}.md",
                    job / 'returns' / f"{r['wp']}.md",
                    ticket_hash=ev.get('ticket'), accepted=ev)
                for reason in reasons:
                    flags.append(f"FLAG {r['wp']}: {reason}")
                if reasons:
                    cannot_close = True
        finally:
            for path in scratch:
                _rmtree(path)
        # Only a fully re-proven job is cleaned: archive first, delete only
        # what this job opened, then scan for anything still left.
        if not cannot_close:
            archive_flags = _close_cleanup(job)
            flags.extend(archive_flags)
            cannot_close = cannot_close or bool(archive_flags)
        leftovers = _leftover_flags(job)
        if leftovers:
            cannot_close = True
            flags.extend(leftovers)
    if lost_line:
        flags.append(lost_line)
    print('\n'.join(flags) if flags else 'OK')
    if lost_line:
        return 3
    return 1 if cannot_close else 0


def wave_sort(r):
    try:
        return int(r['wave'])
    except (TypeError, ValueError):
        return 10 ** 9


def _plan_reserved(rows, tickets, plan):
    reserved = {}
    for r in rows:
        if r['status'] not in ('RUNNING', 'VERIFY'):
            continue
        if r['wp'] in tickets:
            t = tickets[r['wp']]
            reserved[r['wp']] = (list(t['may']), t['resource'])
        elif plan and r['wp'] in plan['wps']:
            p = plan['wps'][r['wp']]
            reserved[r['wp']] = (list(p['may']), p['resource'])
    return reserved


def _eligibility_reason(job, wp, by_wp, plan, tickets, reserved, *, check_branch=False):
    row = by_wp[wp]
    if plan and wp in plan['wps']:
        deps = list(plan['wps'][wp]['depends'])
    elif wp in tickets:
        deps = list(tickets[wp]['depends'])
    else:
        deps = list(row['depends'])
    if plan:
        unresolved = next((d for d in deps if d not in by_wp), None)
    else:
        unresolved = next((d for d in deps if d not in by_wp or d not in tickets), None)
    if unresolved is None and row['wave'] == '-':
        unresolved = next(
            (d for d in deps
             if d in by_wp and (by_wp[d]['wave'] == '-' or by_wp[d]['status'] != 'DONE')),
            deps[0] if deps else '-')
    if unresolved is not None:
        return f'unresolved dependency {unresolved}'
    waiting = next(((d, by_wp[d]['status']) for d in deps
                    if d in by_wp and by_wp[d]['status'] != 'DONE'), None)
    if waiting:
        return f'waiting dependency {waiting[0]} ({waiting[1]})'
    state = ticket_state(wp, tickets, plan)
    if state != 'LINTED':
        return f'split-pending (Ticket {state})'
    if _open_escalation(job, wp):
        return 'escalated: Muse decision required'
    granted = _decisions_granted(job, wp)
    if row['attempt'] >= 2 + 2 * granted:
        return f"attempt cap reached ({row['attempt']}/{2 + 2 * granted})"
    t = tickets.get(wp)
    if t is None:
        return f'split-pending (Ticket {state})'
    for pth in t['may']:
        err = path_lock_error(pth)
        if err:
            return f'lock conflict with {wp} (may-touch): {err}'
    may_owner = next((o for o in sorted(reserved)
                      if any(overlaps(p, q) for p in t['may'] for q in reserved[o][0])),
                     None)
    if may_owner:
        return f'lock conflict with {may_owner} (may-touch)'
    gate_owner = None
    if t['resource']:
        gate_owner = next((o for o in sorted(reserved)
                           if reserved[o][1] and reserved[o][1] == t['resource']), None)
    if gate_owner:
        return f'lock conflict with {gate_owner} (gate-resource: {t["resource"]})'
    if check_branch:
        _toplevel, branch, _head = _git_cwd_info()
        if branch:
            active = {r['wp'] for r in by_wp.values() if r['status'] in ('RUNNING', 'VERIFY')}
            for ev in _events(job):
                if ev.get('type') != 'dispatched' or ev.get('wp') == wp:
                    continue
                ow = ev.get('wp')
                if ow in active and ev.get('branch') and ev.get('branch') == branch:
                    return f'lock conflict with {ow} (branch)'
    return None


def cmd_plan(args):
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    tamper = _refuse_tampered_log(job)
    if tamper:
        return tamper
    if _refuse_goal(job):
        return 2
    rows = _rows_for_decision(job, board_path)
    by_wp = {r['wp']: r for r in rows}
    plan = load_plan(job)
    tickets, _ = parse_tickets(job)
    active = sum(1 for r in rows if r['status'] in ('RUNNING', 'VERIFY'))
    verify_count = sum(1 for r in rows if r['status'] == 'VERIFY')
    if args.separate_worktrees:
        new_allowed = max(0, args.slots - active)
    else:
        new_allowed = max(0, min(args.slots, 1 - active))
    verify_full = args.verify_slots is not None and verify_count >= args.verify_slots
    if verify_full:
        new_allowed = 0
    reserved = _plan_reserved(rows, tickets, plan)
    wait, eligible = [], []
    for r in rows:
        wp = r['wp']
        if r['status'] == 'BLOCKED':
            wait.append((wave_sort(r), wp, 'blocked'))
            continue
        if r['status'] != 'TODO':
            continue
        reason = _eligibility_reason(job, wp, by_wp, plan, tickets, reserved,
                                     check_branch=False)
        if reason:
            wait.append((wave_sort(r), wp, reason))
            continue
        eligible.append(r)
    eligible.sort(key=lambda r: (wave_sort(r), r['wp']))
    dispatch, selected = [], 0
    for r in eligible:
        wp = r['wp']
        reason = _eligibility_reason(job, wp, by_wp, plan, tickets, reserved,
                                     check_branch=False)
        if reason:
            wait.append((wave_sort(r), wp, reason))
            continue
        if verify_full:
            wait.append((wave_sort(r), wp, 'verify capacity full'))
            continue
        if selected >= new_allowed:
            wait.append((wave_sort(r), wp, 'no free slot'))
            continue
        t = tickets[wp]
        dispatch.append(r)
        selected += 1
        reserved[wp] = (list(t['may']), t['resource'])
    wait.sort(key=lambda x: (x[0], x[1]))
    print('DISPATCH NOW:')
    if dispatch:
        for r in dispatch:
            print(f"- {r['wp']} (wave {r['wave']}, attempt {r['attempt']})")
    else:
        print('- none')
    print('WAIT:')
    if wait:
        for _, wp, reason in wait:
            print(f'- {wp}: {reason}')
    else:
        print('- none')
    return 0


def _permission_leaf_values(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _permission_leaf_values(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _permission_leaf_values(value)
    else:
        yield node


def _fence_reasons(worktree, runtime_mode, interaction_mode):
    """Fence prevention for a dispatch thread: runtimeMode full-access +
    interactionMode default, and the worktree permission config allow/deny
    only — any `ask` (or other) value BLOCKs. A missing config is written
    allow-only so the fence is explicit, never implicit."""
    reasons = []
    if str(runtime_mode or '').strip().lower() != 'full-access':
        reasons.append(f'fence runtimeMode must be full-access (got {runtime_mode})')
    if str(interaction_mode or '').strip().lower() != 'default':
        reasons.append(f'fence interactionMode must be default (got {interaction_mode})')
    cfg = Path(worktree) / '.opencode' / 'opencode.json'
    if cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return reasons + ['fence permission config unreadable']
        for value in _permission_leaf_values(data.get('permission', {})):
            text = str(value).strip().lower()
            if text == 'ask':
                reasons.append('fence permission ask BLOCKs (allow/deny only)')
                break
            if text not in ('allow', 'deny'):
                reasons.append(f'fence permission {text!r} BLOCKs (allow/deny only)')
                break
    else:
        try:
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({'permission': {'*': 'allow'}}) + '\n',
                           encoding='utf-8')
        except OSError as exc:
            reasons.append(f'fence permission config unwritable: {exc}')
    return reasons


def _ensure_worktree(repo, worktree, branch, base):
    """Create (or reuse) the lane worktree. Returns '' or a BLOCK reason."""
    worktree = Path(worktree)
    if worktree.is_dir():
        rc, out, _err = _git_run(worktree, 'rev-parse', '--is-inside-work-tree')
        if rc == 0 and out == 'true':
            return ''
        return f'worktree path exists but is not a git worktree: {worktree}'
    if not repo:
        return 'no repo given (pass --repo or run inside the package repo)'
    rc, _out, err = _git_run(repo, 'worktree', 'add', '-q', '-b', branch,
                             str(worktree), base)
    if rc != 0:
        # Branch may already exist (retry lane): attach without -b.
        rc, _out, err = _git_run(repo, 'worktree', 'add', '-q',
                                 str(worktree), branch)
    return '' if rc == 0 else f'git worktree add failed: {err}'


def _save_loser_patch(job, wp, worktree):
    """Loser-lane convention: work from a lane that lost a duplicate-lane
    BLOCK is saved as a patch at runs/<job>/rejected/<WP>-loser.patch."""
    rdir = Path(job) / 'rejected'
    rdir.mkdir(parents=True, exist_ok=True)
    path = rdir / f'{wp}-loser.patch'
    parts = []
    rc, out, _err = _git_run(worktree, 'diff', 'HEAD', '--')
    if rc == 0 and out:
        parts.append(out)
    rc, out, _err = _git_run(worktree, 'ls-files', '--others', '--exclude-standard')
    if rc == 0:
        for name in out.splitlines():
            if not name.strip():
                continue
            parts.append(f'--- untracked: {name}')
            try:
                parts.append((Path(worktree) / name).read_text(
                    encoding='utf-8', errors='replace'))
            except OSError:
                pass
    path.write_text('\n'.join(parts) + ('\n' if parts else ''), encoding='utf-8')
    return path


def _open_t3_thread(wp, model, lane, permissions, opener=None):
    """Open the lane's T3 thread through the injectable opener seam.

    Priority: an in-process `opener` callable, then env overrides
    (`FACTORY_T3_THREAD_ID`, a stub-evidence JSON file, an opener command
    whose stdout JSON carries the thread id, or `FACTORY_T3_STUB=1`).
    No endpoint is invented here, so tests and offline runs never touch
    the network; without a configured opener the door BLOCKs closed.
    """
    if opener is not None:
        result = opener({'wp': wp, 'model': model, 'lane': lane,
                         'permissions': permissions})
        if isinstance(result, dict):
            thread_id = (result.get('threadId') or result.get('thread_id')
                         or result.get('id') or '')
        else:
            thread_id = str(result or '')
        if thread_id.strip():
            return thread_id.strip()
        raise RuntimeError('T3 opener returned no thread id')
    env_thread = os.environ.get('FACTORY_T3_THREAD_ID', '').strip()
    if env_thread:
        return env_thread
    stub_file = os.environ.get('FACTORY_T3_STUB_FILE', '').strip()
    if stub_file:
        data = json.loads(Path(stub_file).read_text(encoding='utf-8'))
        thread_id = str(data.get('threadId') or data.get('thread_id')
                        or data.get('id') or '').strip()
        if thread_id:
            return thread_id
        raise RuntimeError('T3 stub file carries no thread id')
    open_cmd = os.environ.get('FACTORY_T3_OPEN_CMD', '').strip()
    if open_cmd:
        import shlex
        proc = subprocess.run(shlex.split(open_cmd), capture_output=True,
                              text=True, encoding='utf-8', errors='replace',
                              timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f'T3 opener command failed: {proc.stderr.strip()}')
        data = json.loads(proc.stdout)
        thread_id = str(data.get('threadId') or data.get('thread_id')
                        or data.get('id') or '').strip()
        if thread_id:
            return thread_id
        raise RuntimeError('T3 opener command returned no thread id')
    if os.environ.get('FACTORY_T3_STUB', '').strip().lower() in ('1', 'true'):
        return f'stub-{wp.lower()}'
    raise RuntimeError(
        'T3 opener not configured (set FACTORY_T3_THREAD_ID, '
        'FACTORY_T3_STUB_FILE or FACTORY_T3_OPEN_CMD; tests use the stub)')


def _cooling_code(model):
    """Usage-picture guard code for the door: stub seam first, then the
    real local picture for claude/codex models; other providers have no
    local picture and cool down through predispatch's paid guard."""
    stub = os.environ.get('FACTORY_COOLING_STUB', '').strip().lower()
    if stub in ('block', '3'):
        return 3
    if stub in ('allow', '0'):
        return 0
    if stub in ('unknown', '4'):
        return 4
    name = str(model or '').lower()
    provider = None
    if 'claude' in name:
        provider = 'claude'
    elif 'codex' in name:
        provider = 'codex'
    if provider is None:
        return 0
    guard = Path(__file__).resolve().parent / 'usage_picture.py'
    try:
        proc = subprocess.run([sys.executable, str(guard), '--guard',
                               '--provider', provider], capture_output=True,
                              text=True, encoding='utf-8', errors='replace',
                              timeout=30)
        return proc.returncode
    except (OSError, subprocess.SubprocessError):
        return 4


def cmd_dispatch(args, opener=None):
    """The door for every lane: worktree + T3 thread + fence + predispatch.

    BLOCKs (exit 3) on cooling, more parallel paid lanes than the cost
    lock allows (default 1), an uncommitted cost-policy change, a file
    conflict with a running package, or a fence violation. No model name
    is forced for any role.
    An ALLOW is logged in predispatch.log by predispatch itself. On ALLOW
    one `dispatched` event records repo/branch/base, model, the T3 thread
    id and the thread permissions, and the board row goes RUNNING.
    A cooling BLOCK records a `usage_hit` event (never an attempt); after
    the policy threshold of interruptions the STATE text and the events
    log require a Muse decision (`--muse-decision` records it).
    Loser-lane work on a duplicate-lane BLOCK is saved as
    runs/<job>/rejected/<WP>-loser.patch.
    """
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    log_err = _require_log_ok(job)
    if log_err:
        print(f'error: {log_err}', file=sys.stderr)
        return 2
    rows = parse_board(board_path)
    row = next((r for r in rows if r['wp'] == args.wp), None)
    if row is None:
        print(f'error: unknown WP: {args.wp}', file=sys.stderr)
        return 2
    ls = _log_row_state(job, args.wp)
    if ls['status'] != 'TODO':
        print(f'error: dispatch needs a TODO row for {args.wp} (now {ls["status"]})',
              file=sys.stderr)
        return 1
    if _refuse_goal(job):
        return 2
    ticket_path = job / 'tickets' / f'{args.wp}.md'
    model, lane = '', ''
    if ticket_path.is_file():
        from ticket_lint import ticket_fields
        fields = ticket_fields(ticket_path.read_text(encoding='utf-8',
                                                     errors='replace'))
        model = fields.get('Model') or ''
        lane = fields.get('Lane') or ''
    repo = args.repo
    if not repo:
        rc, out, _err = _git_run(job, 'rev-parse', '--show-toplevel')
        repo = out if rc == 0 else ''
    if not repo:
        _top, _branch, _head = _git_cwd_info()
        repo = _top or ''
    worktree = Path(args.worktree) if args.worktree else (
        Path.cwd() / f'{args.wp.lower()}-worktree')
    branch = args.branch or f'work/{args.wp.lower()}'
    err = _ensure_worktree(repo, worktree, branch, args.base or 'HEAD')
    if err:
        print(f'BLOCK {args.wp}: {err}', file=sys.stderr)
        return 3
    fence = _fence_reasons(worktree, args.runtime_mode, args.interaction_mode)
    if args.muse_decision:
        store.append(job, {'type': 'muse_decision', 'wp': args.wp,
                           'decision': args.muse_decision, 'ts': now_iso()})
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import predispatch
    decision, reasons, _fields = predispatch.check_and_log(
        job, args.wp, door=True, cooling_fn=lambda: _cooling_code(model),
        extra_reasons=fence)
    if decision == 'BLOCK':
        joined = ' '.join(reasons).lower()
        if 'cooling' in joined or 'usage guard' in joined:
            store.append(job, {'type': 'usage_hit', 'wp': args.wp,
                               'reason': 'model cooling', 'model': model,
                               'ts': now_iso()})
            threshold = 3
            try:
                threshold = int(predispatch.load_policy().get(
                    'usage_interruptions_before_muse', 3))
            except Exception:
                pass
            if predispatch.usage_interruptions(_events(job), args.wp) >= threshold:
                state = job / 'STATE.md'
                line = (f'Usage interruptions for {args.wp}: '
                        'Muse decision required (see events.jsonl usage_hit).')
                try:
                    text = state.read_text(encoding='utf-8') if state.is_file() else ''
                    if line not in text:
                        with open(state, 'a', encoding='utf-8') as fh:
                            fh.write(line + '\n')
                except OSError:
                    pass
        if ('more than one active' in joined
                or 'second builder on provider' in joined):
            try:
                patch = _save_loser_patch(job, args.wp, worktree)
                print(f'loser patch: {patch}', file=sys.stderr)
            except OSError as exc:
                print(f'warning: cannot save loser patch: {exc}', file=sys.stderr)
        print(f"BLOCK {args.wp}: {'; '.join(reasons)}", file=sys.stderr)
        return 3
    permissions = {'runtimeMode': args.runtime_mode,
                   'interactionMode': args.interaction_mode}
    try:
        thread_id = _open_t3_thread(args.wp, model, lane, permissions, opener)
    except Exception as exc:
        print(f'BLOCK {args.wp}: {exc}', file=sys.stderr)
        return 3
    _rc, head_sha, _err = _git_run(worktree, 'rev-parse', 'HEAD')
    _rc, branch_now, _err = _git_run(worktree, 'rev-parse', '--abbrev-ref', 'HEAD')
    cur_hash = (hashlib.sha256(ticket_path.read_bytes()).hexdigest()
                if ticket_path.is_file() else '')
    with store.lock(job):
        dc = _dispatch_count(job, args.wp)
        store.append(job, {
            'type': 'dispatched', 'wp': args.wp,
            'repo': str(worktree), 'main_repo': str(repo or ''),
            'branch': branch_now or branch,
            'base': head_sha, 'ticket': cur_hash,
            'owner': args.owner or '-', 'attempt': dc + 1,
            'model': model, 'thread_id': thread_id,
            'permissions': permissions, 'worktree': str(worktree),
            'ts': now_iso()})
        plan = load_plan(job)
        rows2 = parse_board(board_path)
        for rr in rows2:
            ls2 = _log_row_state(job, rr['wp'])
            rr['status'] = ls2['status']
            rr['attempt'] = ls2['attempt']
            rr['owner'] = ls2['owner']
            rr['note'] = ls2['note']
            if rr['wp'] == args.wp:
                rr['updated'] = now_iso()
            if plan is not None:
                tickets, _flags = parse_tickets(job)
                rr['ticket'] = ticket_state(rr['wp'], tickets, plan)
        write_board(board_path, rows2)
    print(f'DISPATCHED {args.wp} thread={thread_id} worktree={worktree}')
    return 0


def cmd_transition(args):
    job = Path(args.jobdir)
    board_path = job / 'BOARD.md'
    if not board_path.is_file():
        print(f'error: board missing: {board_path}', file=sys.stderr)
        return 2
    log_err = _require_log_ok(job)
    if log_err:
        print(f'error: {log_err}', file=sys.stderr)
        return 2
    rows = parse_board(board_path)
    row = next((r for r in rows if r['wp'] == args.wp), None)
    if row is None:
        print(f'error: unknown WP: {args.wp}', file=sys.stderr)
        return 2
    # log is truth for state
    ls = _log_row_state(job, args.wp)
    row['status'] = ls['status']
    row['attempt'] = ls['attempt']
    row['owner'] = ls['owner']
    row['note'] = ls['note']
    target = str(args.status).upper()
    if target == 'DONE':
        print(f'error: DONE is not a manual transition for {args.wp}; the only '
              'path to DONE is `board.py accept <job> <wp>` (mechanical proof)',
              file=sys.stderr)
        return 1
    current = row['status']
    provided = args.owner is not None or args.note is not None
    valid = target in STATUSES and (
        (target == current and provided) or target in ALLOWED.get(current, set()))
    if not valid:
        print(f'error: invalid transition {current}->{target} for {args.wp}',
              file=sys.stderr)
        return 1
    if (current == 'BLOCKED' and target in ('TODO', 'STOPPED')
            and _open_escalation(job, args.wp)):
        print(f'error: {args.wp} is escalated; only a recorded Muse decision '
              f'(muse-decision retry|reroute|stop) unblocks it', file=sys.stderr)
        return 1
    if target == 'RUNNING' and _refuse_goal(job):
        return 2
    if target == 'RUNNING' and current != 'RUNNING':
        rows_all = _rows_for_decision(job, board_path)
        by_wp_all = {r['wp']: r for r in rows_all}
        plan = load_plan(job)
        tickets, _ = parse_tickets(job)
        reserved = _plan_reserved(rows_all, tickets, plan)
        reason = _eligibility_reason(job, args.wp, by_wp_all, plan, tickets, reserved, check_branch=True)
        if reason and not reason.startswith('attempt cap reached '):
            print(f'error: {reason}', file=sys.stderr)
            return 1
        dc = _dispatch_count(job, args.wp)
        cap = _attempt_cap(job, args.wp)
        if dc >= cap:
            print(f'error: dispatch cap reached for {args.wp} ({dc}/{cap}); '
                  f'escalated: record a Muse decision '
                  f'(muse-decision retry|reroute|stop) to continue',
                  file=sys.stderr)
            return 1
        if _predispatch_block(job, args.wp):
            return 3
    with store.lock(job):
        ls = _log_row_state(job, args.wp)
        row['status'] = ls['status']
        row['attempt'] = ls['attempt']
        row['owner'] = ls['owner']
        row['note'] = ls['note']
        current = row['status']
        valid = target in STATUSES and (
            (target == current and (args.owner is not None or args.note is not None))
            or target in ALLOWED.get(current, set()))
        if not valid:
            print(f'error: invalid transition {current}->{target} for {args.wp}',
                  file=sys.stderr)
            return 1
        row['status'] = target
        if args.owner is not None:
            row['owner'] = sanitize_cell(args.owner)
        if args.note is not None:
            row['note'] = sanitize_cell(args.note)
        plan = load_plan(job)
        if plan is not None:
            tickets, _flags = parse_tickets(job)
            row['ticket'] = ticket_state(row['wp'], tickets, plan)
        row['updated'] = now_iso()
        if target == 'RUNNING' and current != 'RUNNING':
            toplevel, branch, head_sha = _git_cwd_info()
            ticket_path = job / 'tickets' / f'{args.wp}.md'
            cur_hash = (hashlib.sha256(ticket_path.read_bytes()).hexdigest()
                        if ticket_path.is_file() else '')
            model = ''
            if ticket_path.is_file():
                from ticket_lint import ticket_fields
                model = (ticket_fields(ticket_path.read_text(
                    encoding='utf-8', errors='replace')).get('Model') or '')
            dc = _dispatch_count(job, args.wp)
            ev = {
                'type': 'dispatched', 'wp': args.wp,
                'repo': toplevel or '', 'branch': branch or '',
                'base': head_sha or '',
                'ticket': cur_hash,
                'owner': row['owner'], 'attempt': dc + 1,
                'model': model,
                'ts': now_iso()}
            import return_check
            if ticket_path.is_file() and return_check.proof_mode(
                    ticket_path.read_text(encoding='utf-8', errors='replace'))[0] == 'records':
                ev['records_before'] = _records_before(ticket_path, toplevel)
            store.append(job, ev)
        else:
            blocked = target in ('BLOCKED', 'STOPPED')
            ev = {'type': 'transition', 'wp': args.wp, 'status': target,
                  'owner': row['owner'], 'note': row['note'],
                  'ts': now_iso()}
            if blocked:
                ev['fcode'] = _fcode_from(args.note)
            store.append(job, ev)
            if blocked:
                try:
                    _maybe_escalate(job, args.wp)
                except (OSError, TimeoutError) as exc:
                    print(f'warning: cannot record escalated event: {exc}',
                          file=sys.stderr)
                try:
                    _write_failure_card(
                        job, args.wp, f'{args.wp} {target}',
                        f'{ev["fcode"]}: {str(args.note or "").strip() or "-"}')
                except OSError as exc:
                    print(f'warning: cannot write failure card: {exc}',
                          file=sys.stderr)
        rows2 = parse_board(board_path)
        for rr in rows2:
            ls2 = _log_row_state(job, rr['wp'])
            rr['status'] = ls2['status']
            rr['attempt'] = ls2['attempt']
            rr['owner'] = ls2['owner']
            rr['note'] = ls2['note']
            if rr['wp'] == args.wp:
                rr['updated'] = row['updated']
                rr['ticket'] = row.get('ticket', rr.get('ticket', '-'))
            if plan is not None:
                tickets, _flags = parse_tickets(job)
                rr['ticket'] = ticket_state(rr['wp'], tickets, plan)
        write_board(board_path, rows2)
    out = _log_row_state(job, args.wp)
    row['status'] = out['status']
    row['attempt'] = out['attempt']
    row['owner'] = out['owner']
    row['note'] = out['note']
    print(format_row(row))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Work-package board.')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('init')
    p.add_argument('jobdir')
    p.add_argument('--frozen', default='')
    p.add_argument('--plan', default=None)
    p = sub.add_parser('reconcile')
    p.add_argument('jobdir')
    p.add_argument('--stale-minutes', type=int, default=60)
    p.add_argument('--frozen', default='')
    p.add_argument('--close-check', action='store_true')
    p = sub.add_parser('plan')
    p.add_argument('jobdir')
    p.add_argument('--slots', type=int, required=True)
    p.add_argument('--verify-slots', type=int, default=None)
    p.add_argument('--separate-worktrees', action='store_true')
    p = sub.add_parser('confirm-goal',
                       help="Muse records goal confirmation from the owner's verbatim words")
    p.add_argument('jobdir')
    p.add_argument('--by', default=None)
    p = sub.add_parser('approve',
                       help='record paid-model approval (model, scope, owner words)')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p.add_argument('--model', required=True)
    p.add_argument('--scope', default=None)
    p.add_argument('--words', required=True)
    p.add_argument('--by', default='muse')
    p = sub.add_parser('restart',
                       help='WP-08: record one Muse restart for a stuck lane')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p.add_argument('--by', default='muse')
    p = sub.add_parser('muse-decision',
                       help='record Muse decision on an escalated package (retry|reroute|stop)')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p.add_argument('--decision', required=True, choices=('retry', 'reroute', 'stop'))
    p.add_argument('--by', default='muse')
    p = sub.add_parser('status')
    p.add_argument('jobdir')
    p = sub.add_parser('report',
                       help='one status line per WP from the events ledger')
    p.add_argument('jobdir')
    p = sub.add_parser('transition')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p.add_argument('status')
    p.add_argument('--owner', default=None)
    p.add_argument('--note', default=None)
    p = sub.add_parser('accept',
                       help='the only path to DONE: mechanical proof of one package')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p = sub.add_parser('plan-proof',
                       help='prove the PLAN went through the plan template (hashes)')
    p.add_argument('jobdir')
    p.add_argument('--template', default=None)
    p.add_argument('--prompt', default=None)
    p.add_argument('--thread', default=None)
    p.add_argument('--record', action='store_true')
    p = sub.add_parser('dispatch',
                       help='the door: worktree + T3 thread + fence + predispatch ALLOW')
    p.add_argument('jobdir')
    p.add_argument('wp')
    p.add_argument('--repo', default=None)
    p.add_argument('--worktree', default=None)
    p.add_argument('--branch', default=None)
    p.add_argument('--base', default='HEAD')
    p.add_argument('--runtime-mode', default='full-access')
    p.add_argument('--interaction-mode', default='default')
    p.add_argument('--owner', default=None)
    p.add_argument('--muse-decision', default=None)
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    if args.command == 'init':
        return cmd_init(args)
    if args.command == 'reconcile':
        return cmd_reconcile(args)
    if args.command == 'plan':
        return cmd_plan(args)
    if args.command == 'confirm-goal':
        return cmd_confirm_goal(args)
    if args.command == 'approve':
        return cmd_approve(args)
    if args.command == 'restart':
        return cmd_restart(args)
    if args.command == 'muse-decision':
        return cmd_muse_decision(args)
    if args.command == 'status':
        return cmd_status(args)
    if args.command == 'report':
        return cmd_report(args)
    if args.command == 'accept':
        return cmd_accept(args)
    if args.command == 'plan-proof':
        return cmd_plan_proof(args)
    if args.command == 'dispatch':
        return cmd_dispatch(args)
    return cmd_transition(args)


if __name__ == '__main__':
    sys.exit(main())
