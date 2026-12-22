#!/usr/bin/env python3
"""Predispatch gate: no dispatch without ticket fields, policy, paid approval.

Checks dispatch fields, the declared harness and lane, the job intent card,
cost_policy.yaml, concurrent work on BOARD.md, the attempt cap,
and — for paid tickets only — `usage_picture.py --guard` (BLOCK or UNKNOWN
stops paid dispatch). Stations are roles: no model name is forced anywhere
here; the owner chooses the model per station. A `cost_lock:` line in the
ticket header or the job PLAN.md governs how many parallel paid lanes may
run (default 1 from policy); an uncommitted cost_policy.yaml (git diff
against HEAD) BLOCKs. Two RUNNING/VERIFY tickets may not touch the same
file (May touch overlap BLOCKs on every dispatch path). Builder lanes
additionally require the recorded GSD load trace
`evidence/gsd-load-WP-nn.txt` carrying a `GSD PROVEN` line
(supervision_watch --skills output); without it the ticket BLOCKs with
`GSD missing`. Pre-dispatch the builder session does not exist yet, so the
orchestrator records its own session's line into the WP trace file before
dispatch; the builder lane still proves its own skill load by name/path
before building. Prints ALLOW or BLOCK with reasons; exit 0 on ALLOW,
3 on BLOCK. Every check appends one auditable line to the job's
predispatch.log (timestamp, ticket, model, paid, decision, reasons).
Free tickets never trigger the usage call.
"""
import argparse, hashlib, re, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store
from ticket_lint import (NON_BUILDER_LANES, dispatch_field_errors, may_touch,
                         rules_errors, ticket_fields)

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / 'cost_policy.yaml'
GUARD_SCRIPT = Path(__file__).resolve().parent / 'usage_picture.py'
INTENT_SECTIONS = ('Owner words', 'Goal', 'Bar', 'Must not change', 'Speed and cost',
                   'Proof of done', 'Gates')
DEFAULTS = {
    'single_lane_models': [],
    'forbidden_builder_harnesses': [],
    'free_models': [],
    # Empty = no restriction: the owner picks any model for any station.
    'orchestrator_models': [],
    'max_concurrent_paid': 1,
    'max_attempts': 2,
    'max_builders_per_provider': 1,
    'usage_interruptions_before_muse': 3,
    'usage_guard_block_stops_paid': True,
    'usage_guard_unknown_stops_paid': True,
}


def load_policy(path=None):
    """Flat YAML subset with inline lists; file values override defaults."""
    path = Path(path) if path else DEFAULT_POLICY
    policy = dict(DEFAULTS)
    for line in path.read_text(encoding='utf-8').splitlines():
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):\s*(.+?)\s*$', line)
        if not m:
            continue
        key, raw = m.groups()
        if isinstance(DEFAULTS.get(key), list):
            if not re.fullmatch(r'\[\s*(?:[\w./:\-]+\s*(?:,\s*[\w./:\-]+\s*)*)?\]', raw):
                raise ValueError(f'{key} must be an inline list of names')
            value = [name.strip().lower() for name in raw[1:-1].split(',') if name.strip()]
        elif raw == 'true':
            value = True
        elif raw == 'false':
            value = False
        else:
            try:
                value = int(raw)
            except ValueError:
                value = raw
        policy[key] = value
    return policy


def _find_ticket_path(jobdir, wp):
    tdir = Path(jobdir) / 'tickets'
    found = None
    if tdir.is_dir():
        for path in sorted(tdir.glob('*.md')):
            text = path.read_text(encoding='utf-8', errors='replace')
            heading = re.search(r'^#\s*(WP-\d+)', text, re.M)
            if path.stem == wp or (heading and heading.group(1) == wp):
                found = path
                if path.stem == wp:
                    break
    return found


def _find_ticket(jobdir, wp):
    path = _find_ticket_path(jobdir, wp)
    return path.read_text(encoding='utf-8', errors='replace') if path else None


def _retry_after_failure_reason(events, wp, model, ticket_hash):
    """Reason when this wp retries the same ticket+model after a failure event."""
    dispatched = None
    failures = []
    cleared = False
    for ev in events:
        if ev.get('wp') != wp:
            continue
        etype = ev.get('type')
        if etype == 'dispatched':
            dispatched = ev
            failures = []
            cleared = False
        elif etype == 'rejected' or (
                etype == 'transition'
                and (str(ev.get('status') or '').upper() in ('BLOCKED', 'STOPPED')
                     or ev.get('fcode'))):
            failures.append(ev)
            cleared = False
        elif etype == 'muse_decision' and failures:
            cleared = True
    if dispatched is None or not failures or cleared:
        return None
    d_ts = dispatched.get('ts')
    after = [ev for ev in failures
             if not (d_ts and ev.get('ts')) or str(ev.get('ts')) > str(d_ts)]
    if not after:
        return None
    failure = after[-1]
    current = str(model or '').strip().lower()
    if not current or str(dispatched.get('model') or '').strip().lower() != current:
        return None
    if not ticket_hash or dispatched.get('ticket') != ticket_hash:
        return None
    return (f"same ticket and model as last dispatch after failure "
            f"{failure.get('fcode') or 'F0'}: reroute to Muse before retrying")


def _board_rows(jobdir):
    path = Path(jobdir) / 'BOARD.md'
    rows = {}
    if not path.is_file():
        return rows
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        # tolerate note cells containing '|' by rejoining like board.py
        if len(cells) > 10:
            cells = cells[:8] + ['|'.join(cells[8:-1]).strip(), cells[-1]]
        if len(cells) == 10 and re.fullmatch(r'WP-\d+', cells[0]):
            try:
                attempt = int(cells[6])
            except ValueError:
                attempt = 0
            rows[cells[0]] = {'status': cells[1], 'attempt': attempt}
    return rows


def _active_tickets(jobdir, rows, exclude_wp):
    """(wp, fields, may_touch paths) for each RUNNING/VERIFY ticket."""
    for wp, row in rows.items():
        if wp == exclude_wp or row['status'] not in ('RUNNING', 'VERIFY'):
            continue
        text = _find_ticket(jobdir, wp)
        if text:
            yield wp, ticket_fields(text), may_touch(text)


def _paths_overlap(a, b):
    """True when may-touch paths are equal or one is a directory of the other."""
    a = str(a).strip().rstrip('/')
    b = str(b).strip().rstrip('/')
    return bool(a) and bool(b) and (a == b or b.startswith(a + '/')
                                    or a.startswith(b + '/'))


_COST_LOCK_RE = re.compile(r'^(?:cost_lock|max_concurrent_paid)[ \t]*:[ \t]*(\d+)',
                           re.M | re.I)


def _cost_lock_limit(jobdir, ticket_text):
    """Parallel paid lanes allowed by the job's lock, or None for the policy
    default (1). The ticket header wins over the job PLAN.md."""
    for text in (ticket_text or '',):
        m = _COST_LOCK_RE.search(text)
        if m:
            return int(m.group(1))
    try:
        plan_text = (Path(jobdir) / 'PLAN.md').read_text(encoding='utf-8',
                                                          errors='replace')
    except OSError:
        return None
    m = _COST_LOCK_RE.search(plan_text)
    return int(m.group(1)) if m else None


def _policy_dirty_on_disk(path=None):
    """True when the policy file differs from committed HEAD (git diff)."""
    p = Path(path) if path else DEFAULT_POLICY
    try:
        top = subprocess.run(['git', '-C', str(p.parent), 'rev-parse',
                              '--show-toplevel'],
                             capture_output=True, text=True, encoding='utf-8',
                             errors='replace', timeout=30)
        if top.returncode != 0:
            return False
        root = Path(top.stdout.strip())
        rel = p.resolve().relative_to(root.resolve())
        proc = subprocess.run(['git', '-C', str(root), 'diff', '--quiet',
                               'HEAD', '--', str(rel)],
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=30)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return proc.returncode == 1


def _provider_of(model):
    """Provider segment of `provider/model`, lowercased; '' when unprefixed."""
    name = str(model or '').strip().lower()
    return name.split('/', 1)[0] if '/' in name else ''


def effective_attempt_count(events, wp):
    """Dispatched events that count as attempts: a usage/cooling hit never
    counts (dispatched events flagged `usage_hit`, and bare `usage_hit`
    events, are interruptions, not attempts)."""
    return sum(1 for ev in events
               if ev.get('type') == 'dispatched' and ev.get('wp') == wp
               and not ev.get('usage_hit'))


def effective_attempt_cap(events, wp, base):
    """Policy `max_attempts`, plus 2 fresh attempts per recorded Muse
    retry/reroute decision (mirrors board.py _attempt_cap, so a Muse
    decision unblocking an escalated package actually admits the retry)."""
    granted = sum(1 for ev in events
                  if ev.get('type') == 'muse_decision' and ev.get('wp') == wp
                  and str(ev.get('decision') or '').lower().startswith(
                      ('retry', 'reroute')))
    return int(base) + 2 * granted


def usage_interruptions(events, wp):
    """Usage hits for wp since the last recorded Muse decision."""
    n = 0
    for ev in events:
        if ev.get('wp') != wp:
            continue
        if ev.get('type') == 'muse_decision':
            n = 0
        elif ev.get('type') == 'usage_hit' or (
                ev.get('type') == 'dispatched' and ev.get('usage_hit')):
            n += 1
    return n


def _is_paid(model, free_models=()):
    if not model:
        return False
    name = str(model).strip().lower()
    free = {str(m).strip().lower() for m in (free_models or ())}
    return name not in free


def _gsd_trace_ok(jobdir, wp):
    """WP-03: the recorded GSD load trace for this ticket's lane —
    evidence/gsd-load-WP-nn.txt carrying a `GSD PROVEN skill=... path=...`
    line (supervision_watch --skills output). Pre-dispatch the builder
    session does not exist yet, so the orchestrator records its own
    session's line (optionally suffixed `recorded_by=orchestrator
    session=<id>`); the builder lane still proves its own load by
    name/path before building. A declaration is not a trace."""
    path = Path(jobdir) / 'evidence' / f'gsd-load-{wp}.txt'
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    return any(re.match(r'GSD PROVEN skill=\S+ path=\S+', line)
               for line in text.splitlines())


def _run_guard(model=None):
    # Usage routing only: map the model family to its usage pool for the
    # guard query; this never restricts which model the owner may choose.
    name = str(model or '').strip().lower().split('/')[-1]
    prov = ('claude' if name.startswith('claude')
            else 'codex' if name.startswith(('gpt', 'codex')) else None)
    cmd = [sys.executable, str(GUARD_SCRIPT), '--guard']
    if prov:
        cmd += ['--provider', prov]
    proc = subprocess.run(cmd,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')
    return proc.returncode


def _intent_errors(jobdir):
    path = jobdir / 'INTENT.md'
    try:
        text = path.read_text(encoding='utf-8-sig')
    except FileNotFoundError:
        return ['missing INTENT.md']
    except (OSError, UnicodeError):
        return ['INTENT.md unreadable']
    sections = {}
    section = None
    for line in text.splitlines():
        heading = re.fullmatch(r'(#{1,2})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*', line)
        if heading:
            section = heading[2] if heading[1] == '##' else None
            if section in INTENT_SECTIONS:
                sections.setdefault(section, False)
        elif section in sections:
            body = re.sub(r'^(?:[-+*>]|\d+[.)])\s+', '', line.strip())
            if body and not body.startswith(('<', '#')):
                sections[section] = True
    return [f'INTENT.md {"empty" if name in sections else "missing"} section: {name}'
            for name in INTENT_SECTIONS if not sections.get(name)]


def check(jobdir, wp, policy=None, guard_fn=None, door=False, cooling_fn=None,
          extra_reasons=(), policy_dirty=None):
    """Return (decision, reasons, fields) for the ticket's declared dispatch.

    `door=True` (board.py dispatch) adds the door-only rules: at most
    `max_builders_per_provider` active builder lanes per provider (or the
    job's `cost_lock:` when set), and the cooling picture via `cooling_fn`
    (0-arg -> usage_picture guard code). `policy_dirty=None` auto-detects an
    uncommitted policy file via git diff; pass True/False to force it.
    `extra_reasons` carries fence reasons the caller already proved.
    """
    jobdir = Path(jobdir)
    reasons = []
    fields = ticket_fields('')
    policy_path = policy if isinstance(policy, (str, Path)) else None
    try:
        if policy is None or isinstance(policy, (str, Path)):
            policy = load_policy(policy)
    except Exception:
        policy = dict(DEFAULTS)
        reasons.append('cost policy unreadable')
    dirty = (_policy_dirty_on_disk(policy_path) if policy_dirty is None
             else bool(policy_dirty))
    if dirty:
        reasons.append('cost policy uncommitted: cost_policy.yaml differs '
                       'from HEAD (commit it before dispatch)')
    text = _find_ticket(jobdir, wp)
    field_errors = []
    if text is None:
        reasons.append('missing ticket')
    else:
        fields = ticket_fields(text)
        field_errors = dispatch_field_errors(text)
        field_errors.extend(_intent_errors(jobdir))
        harness = (fields['Harness'] or '').lower()
        lane = (fields['Lane'] or '').lower()
        if lane == 'orchestrator':
            header = text.partition('\nRules:')[0]
            skills = re.search(r'^Skills:[ \t]*([^\n]*)', header, re.M)
            if not skills or 'fable-loop' not in re.split(r'[,\s]+', skills[1].lower()):
                field_errors.append('orchestrator requires Skills: fable-loop')
            # No forced orchestrator model: any model the owner chose passes.
        elif lane not in NON_BUILDER_LANES and any(
                harness == name or harness.startswith(name + '-')
                for name in policy['forbidden_builder_harnesses']):
            field_errors.append(f'builder harness {harness} is not allowed')
        reasons += field_errors
        reasons += rules_errors(text)
        # WP-03: builder lanes dispatch only with a recorded GSD load trace;
        # orchestrator and non-builder lanes carry their own proof.
        lane = (fields['Lane'] or '').strip().lower()
        if lane and lane != 'orchestrator' and lane not in NON_BUILDER_LANES \
                and not _gsd_trace_ok(jobdir, wp):
            reasons.append('GSD missing')
    rows = _board_rows(jobdir)
    active = list(_active_tickets(jobdir, rows, wp))
    lock = _cost_lock_limit(jobdir, text) if text else None
    # File conflict on every dispatch path: a May-touch overlap with a
    # RUNNING/VERIFY ticket BLOCKs. The wording carries 'more than one
    # active' so board.py's loser-patch saver fires without a board change.
    mine = may_touch(text) if text else []
    if mine:
        for other_wp, _ofields, opaths in active:
            overlap = sorted({p for p in mine
                              if any(_paths_overlap(p, o) for o in opaths)})
            if overlap:
                reasons.append(
                    f"file conflict (may-touch): more than one active lane "
                    f"touches {', '.join(overlap)} (with {other_wp})")
    # Generic policy mechanism only: names listed in policy (repo policy
    # lists none) may run one lane at a time; nothing is hardcoded here.
    for name in policy['single_lane_models']:
        pattern = re.compile(rf'(?<![a-z0-9]){re.escape(name)}', re.I)
        count = sum(bool(pattern.search(active_fields['Model'] or ''))
                    for _wp, active_fields, _paths in [*active, (wp, fields, [])])
        if count > 1:
            reasons.append(f'more than one active {name} lane on BOARD including this dispatch')
    reasons += [str(r) for r in extra_reasons]
    if door:
        lane_low = (fields['Lane'] or '').strip().lower()
        provider = _provider_of(fields['Model'])
        if (provider and lane_low and lane_low != 'orchestrator'
                and lane_low not in NON_BUILDER_LANES):
            # One builder per provider pool by default; a cost_lock says more.
            if lock is not None:
                cap = lock
            else:
                try:
                    cap = int(policy.get('max_builders_per_provider', 1))
                except (TypeError, ValueError):
                    cap = 1
            n_active = 0
            for _wp, active_fields, _paths in active:
                a_lane = (active_fields.get('Lane') or '').strip().lower()
                if (a_lane and a_lane != 'orchestrator'
                        and a_lane not in NON_BUILDER_LANES
                        and _provider_of(active_fields.get('Model')) == provider):
                    n_active += 1
            if n_active >= cap:
                reasons.append(f'second builder on provider {provider}')
    if cooling_fn is not None:
        try:
            code = cooling_fn()
        except Exception:
            code = 4
        if code == 3:
            reasons.append('model cooling (usage picture)')
        elif code != 0:
            reasons.append('model cooling UNKNOWN (usage picture)')
    row = rows.get(wp)
    # Attempts from log only (one truth); usage hits never count as attempts.
    try:
        evs = store.read_events(jobdir)
    except ValueError:
        evs = None
        reasons.append('events log broken')
    if evs is not None:
        attempt_n = effective_attempt_count(evs, wp)
        cap_n = effective_attempt_cap(evs, wp, policy['max_attempts'])
    else:
        attempt_n = 0
        cap_n = int(policy['max_attempts'])
    if attempt_n >= cap_n:
        reasons.append(f"attempt cap reached ({attempt_n}/{cap_n})")
    if evs is not None:
        try:
            threshold = int(policy.get('usage_interruptions_before_muse', 3))
        except (TypeError, ValueError):
            threshold = 3
        if usage_interruptions(evs, wp) >= threshold:
            reasons.append(
                f'Muse decision required after {threshold} usage interruptions')
    if evs is not None and text is not None:
        ticket_path = _find_ticket_path(jobdir, wp)
        ticket_hash = (hashlib.sha256(ticket_path.read_bytes()).hexdigest()
                       if ticket_path else None)
        retry = _retry_after_failure_reason(evs, wp, fields['Model'], ticket_hash)
        if retry:
            reasons.append(retry)
    free_models = policy.get('free_models', ())
    paid = _is_paid(fields['Model'], free_models)
    declared_paid = (fields['Paid'] or '').lower()
    if fields['Model'] and declared_paid in ('yes', 'no') and paid != (declared_paid == 'yes'):
        reasons.append(f'Paid={declared_paid} disagrees with {"paid" if paid else "free"} Model')
    if paid:
        approved = False
        if evs is not None:
            tmodel = str(fields.get('Model') or '').strip().lower()
            for ev in evs:
                if ev.get('type') != 'approve' or ev.get('wp') != wp:
                    continue
                if str(ev.get('model') or '').strip().lower() != tmodel:
                    continue
                words = ev.get('words') or ev.get('owner_words') or ev.get('reason') or ''
                if not str(words).strip():
                    continue
                scope = ev.get('scope')
                if scope is not None and str(scope).strip() != '':
                    scopes = {s.strip() for s in re.split(r'[,\s]+', str(scope)) if s.strip()}
                    if wp not in scopes:
                        continue
                approved = True
                break
        if not approved:
            reasons.append('missing approval event for paid model')
    # A paid model's false free declaration still goes through the usage guard.
    if paid and (not field_errors or declared_paid == 'no'):
        running = sum(_is_paid(active_fields['Model'], free_models)
                      for _wp, active_fields, _paths in active)
        # The job's cost lock governs; without one the policy default (1) does.
        paid_cap = lock if lock is not None else int(policy['max_concurrent_paid'])
        if running >= paid_cap:
            reasons.append(f"max_concurrent_paid reached ({running}/{paid_cap})")
        guard = guard_fn or (lambda: _run_guard(fields['Model']))
        try:
            code = guard()
        except Exception:
            code = 4
        if code == 3 and policy['usage_guard_block_stops_paid']:
            reasons.append('usage guard BLOCK')
        elif code != 0 and policy['usage_guard_unknown_stops_paid']:
            reasons.append('usage guard UNKNOWN')
    return ('BLOCK' if reasons else 'ALLOW'), reasons, fields


def _append_log(log_path, wp, fields, decision, reasons, free_models=()):
    clean = lambda v: str(v).replace('|', '/').replace('\n', ' ').strip() or '-'
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    model = fields['Model']
    paid = ('yes' if _is_paid(model, free_models) else 'no') if model else '-'
    line = (f"{stamp} ticket={clean(wp)} model={clean(model or '-')}"
            f" paid={paid} decision={decision}"
            f" reasons={clean('; '.join(reasons) or '-')}\n")
    with open(log_path, 'a', encoding='utf-8') as fh:
        fh.write(line)


def _policy_free_models(policy=None):
    try:
        loaded = policy if isinstance(policy, dict) else load_policy(policy)
    except Exception:
        loaded = DEFAULTS
    return loaded.get('free_models', ())


def check_and_log(jobdir, wp, policy=None, guard_fn=None, log_path=None,
                  door=False, cooling_fn=None, extra_reasons=(), policy_dirty=None):
    decision, reasons, fields = check(jobdir, wp, policy=policy,
                                      guard_fn=guard_fn, door=door,
                                      cooling_fn=cooling_fn,
                                      extra_reasons=extra_reasons,
                                      policy_dirty=policy_dirty)
    target = Path(log_path) if log_path else Path(jobdir) / 'predispatch.log'
    try:
        _append_log(target, wp, fields, decision, reasons, _policy_free_models(policy))
    except Exception:
        pass
    return decision, reasons, fields


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Predispatch gate: ALLOW (exit 0) or BLOCK (exit 3).')
    parser.add_argument('jobdir')
    parser.add_argument('wp')
    parser.add_argument('--policy', default=None)
    parser.add_argument('--log', default=None)
    args = parser.parse_args(argv)
    decision, reasons, _fields = check_and_log(
        Path(args.jobdir), args.wp, policy=args.policy, log_path=args.log)
    if decision == 'ALLOW':
        print(f'ALLOW {args.wp}')
        return 0
    print(f"BLOCK {args.wp}: {'; '.join(reasons)}")
    return 3


if __name__ == '__main__':
    sys.exit(main())
