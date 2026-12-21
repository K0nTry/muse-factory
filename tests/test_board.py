import hashlib, json, random, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
HEADER = '| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |'
_GOAL_LINES = ['Goal: ship the thing',
               'Done means: the thing works and the tests pass',
               'Not-count example: code merged without passing tests']
_GOAL_REQUEST = ('Please ship the thing: it works end to end and the tests pass; '
                 'merging code without passing tests would not count.\n')
_TICKET_SPECS = {}


def _run(*args, cwd=None):
    return subprocess.run([sys.executable, str(BOARD), *map(str, args)], capture_output=True,
                          text=True, encoding='utf-8', errors='replace', cwd=cwd)


def _git(repo, *args):
    proc = subprocess.run(['git', '-c', 'user.name=test',
                           '-c', 'user.email=test@example.invalid',
                           '-c', 'commit.gpgsign=false', *args],
                          cwd=repo, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _confirm_goal(job):
    proc = _run('confirm-goal', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def _write_goal_request(job):
    req = job / 'GOAL-REQUEST.md'
    if not req.exists():
        req.write_text(_GOAL_REQUEST, encoding='utf-8')
    intent = job / 'INTENT.md'
    if not intent.exists():
        headings = (ROOT / 'templates' / 'intent.md').read_text(encoding='utf-8').splitlines()
        intent.write_text('\n'.join(f'{line}\n\nAgreed details.\n'
                                    for line in headings if line.startswith('## ')),
                          encoding='utf-8')


def _gsd_trace(job, wp):
    """WP-03 fixture: recorded GSD load trace for builder-lane dispatches."""
    edir = Path(job) / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f'gsd-load-{wp}.txt').write_text(
        'GSD PROVEN skill=gsd-fast '
        'path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n', encoding='utf-8')


def _ticket(job, wp, deps='none', may=('src/a.py',), gate='python -m pytest -q',
            gate_resource=None, checks=None, reads=None, plan_rev=None, goal='goal text'):
    tdir = job / 'tickets'
    tdir.mkdir(parents=True, exist_ok=True)
    lines = [f'# {wp}', 'Milestone: M1', 'Harness: opencode', 'Lane: builder',
             'Model: opencode/muse-ember-1.1-free', 'Effort: max', 'Paid: no',
             'Approval: not-required']
    if plan_rev is not None:
        lines.append(f'Plan rev: {plan_rev}')
    if goal is not None:
        lines.append(f'Goal: {goal}')
    lines += [f'Depends on: {deps}', 'May touch:']
    lines += [f'- {p}' for p in may]
    lines.append('Tasks:')
    lines.append('1. do it')
    if gate is not None:
        lines.append(f'Gate: {gate}')
    if gate_resource is not None:
        lines.append(f'Gate resource: {gate_resource}')
    if checks is not None:
        lines.append('Checks:')
        lines += [f'- {c}: check text' for c in checks]
    if reads is not None:
        lines.append('Reads:')
        lines += [f'- {r}' for r in reads]
    _rules = (ROOT / 'templates' / 'ticket.md').read_text(encoding='utf-8')
    lines += _rules[_rules.index('\nRules:') + 1:].splitlines()
    (tdir / f'{wp}.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    _gsd_trace(job, wp)
    _TICKET_SPECS[(str(job), wp)] = dict(
        wp=wp, deps=deps, may=tuple(may), gate=gate, gate_resource=gate_resource,
        checks=tuple(checks) if checks else (),
        reads=tuple(reads) if reads else None, goal=goal, plan_rev=plan_rev)


def _wp_section(wp, deps='none', may=('src/a.py',), gate='python gate1.py',
                checks=('C-01',), reads=None, gate_resource=None, goal='goal text'):
    lines = [f'### {wp}: title', 'Milestone: M1']
    if goal:
        lines.append(f'Goal: {goal}')
    lines += ['Difficulty: S', f'Depends on: {deps}', 'May touch:']
    lines += [f'- {p}' for p in may]
    lines.append('Tasks:')
    lines.append('1. do it')
    if gate is not None:
        lines.append(f'Gate: {gate}')
    if gate_resource is not None:
        lines.append(f'Gate resource: {gate_resource}')
    lines.append('Checks:')
    lines += [f'{c}: check text' for c in checks]
    if reads is not None:
        lines.append('Reads:')
        lines += [f'- {r}' for r in reads]
    return lines


def _plan_text(specs, rev='r1', frozen='', top_checks=None):
    lines = [f'Plan rev: {rev}', 'Goal milestone: M1', 'Design anchors: docs/arch.md',
             *_GOAL_LINES,
             f'Frozen: {frozen}' if frozen else 'Frozen: none',
             'Allowed paths: src/, docs/']
    if top_checks:
        lines.append('Checks:')
        lines += [f'{c}: global check' for c in top_checks]
    for spec in specs:
        lines += _wp_section(**spec)
    return '\n'.join(lines) + '\n'


def _write_plan(job, text):
    job.mkdir(parents=True, exist_ok=True)
    path = job / 'PLAN.md'
    path.write_text(text, encoding='utf-8')
    _write_goal_request(job)
    _confirm_goal(job)
    return path


def _rows(job):
    out = {}
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) == 10 and cells[0].startswith('WP-'):
            out[cells[0]] = cells
    return out


def _set_cell(job, wp, idx, value):
    path = job / 'BOARD.md'
    lines = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith(f'| {wp} |'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            cells[idx] = value
            line = '| ' + ' | '.join(cells) + ' |'
        lines.append(line)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _sections(out):
    lines = out.splitlines()
    di = lines.index('DISPATCH NOW:')
    wi = lines.index('WAIT:')
    return '\n'.join(lines[di + 1:wi]), '\n'.join(lines[wi + 1:])


def _init(job):
    specs = [s for (j, _wp), s in sorted(_TICKET_SPECS.items()) if j == str(job)]
    if specs:
        # Ticket-dir jobs now need a gate-passing PLAN mirroring the tickets,
        # or plan/transition-to-RUNNING refuse them.
        rev = next((s['plan_rev'] for s in specs if s['plan_rev']), 'r1')
        lines = ['# PLAN', f'Plan rev: {rev}', 'Goal milestone: M1',
                 'Design anchors: docs/arch.md', *_GOAL_LINES, 'Frozen: none',
                 'Allowed paths: src/, docs/']
        for s in specs:
            kw = {k: v for k, v in s.items() if k != 'plan_rev'}
            lines += _wp_section(**kw)
        job.mkdir(parents=True, exist_ok=True)
        (job / 'PLAN.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        _write_goal_request(job)
    proc = _run('init', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    if specs:
        _confirm_goal(job)
    return proc


def test_init_waves_and_conflicts_both_ways(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', deps='WP-001', may=('src/b.py',), gate='python gate2.py')
    _ticket(job, 'WP-003', deps='WP-002', may=('src/a.py',), gate='python gate3.py')
    _init(job)
    assert (job / 'BOARD.md').read_text(encoding='utf-8').splitlines()[0] == HEADER
    rows = _rows(job)
    assert [rows[w][2] for w in ('WP-001', 'WP-002', 'WP-003')] == ['1', '2', '3']
    assert [rows[w][9] for w in ('WP-001', 'WP-002', 'WP-003')] == ['LINTED', 'LINTED', 'LINTED']
    assert 'WP-003' in rows['WP-001'][4]
    assert 'WP-001' in rows['WP-003'][4]
    assert rows['WP-002'][4] == '-'


def test_plan_dependency_wait(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', deps='WP-001', may=('src/b.py',), gate='python gate2.py')
    _init(job)
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    assert proc.returncode == 0, proc.stderr
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' in dispatch
    assert 'waiting dependency WP-001 (TODO)' in wait


def test_plan_may_touch_directory_prefix_conflict(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/',), gate='python gate1.py')
    _ticket(job, 'WP-002', may=('src/a.py',), gate='python gate2.py')
    _init(job)
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' in dispatch
    assert 'lock conflict with WP-001 (may-touch)' in wait


def test_plan_gate_resource_conflict(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python -m pytest tests/test_a.py')
    _ticket(job, 'WP-002', may=('src/b.py',), gate='python -m pytest tests/test_b.py')
    _init(job)
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' in dispatch
    assert 'lock conflict with WP-001 (gate-resource: test-suite)' in wait


def test_plan_explicit_distinct_gate_resources_dispatch_parallel(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python -m pytest tests/test_a.py',
            gate_resource='pytest-a')
    _ticket(job, 'WP-002', may=('src/b.py',), gate='python -m pytest tests/test_b.py',
            gate_resource='pytest-b')
    _init(job)
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' in dispatch and 'WP-002' in dispatch
    assert wait.strip() == '- none'


def test_gate_resource_explicit(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python -m pytest -q',
            gate_resource='none')
    _ticket(job, 'WP-002', may=('src/b.py',), gate='python -m pytest -q')
    _init(job)
    rows = _rows(job)
    # Gate resource: none = no declaration, so both derive test-suite
    assert 'WP-002' in rows['WP-001'][4] and 'WP-001' in rows['WP-002'][4]
    _ticket(job, 'WP-003', may=('src/c.py',), gate='python gate3.py',
            gate_resource='shared-db')
    _ticket(job, 'WP-004', may=('src/d.py',), gate='python gate4.py',
            gate_resource='shared-db')
    _init(job)
    rows = _rows(job)
    assert 'WP-004' in rows['WP-003'][4] and 'WP-003' in rows['WP-004'][4]


def test_plan_verify_holds_locks(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', may=('src/a.py',), gate='python gate2.py')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    assert _run('transition', job, 'WP-001', 'VERIFY').returncode == 0
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    dispatch, wait = _sections(proc.stdout)
    assert dispatch.strip() == '- none'
    assert 'lock conflict with WP-001 (may-touch)' in wait


def test_plan_same_worktree_cap(tmp_path):
    job = tmp_path / 'job'
    for i, wp in enumerate(('WP-001', 'WP-002', 'WP-003'), 1):
        _ticket(job, wp, may=(f'src/f{i}.py',), gate=f'python gate{i}.py')
    _init(job)
    dispatch, wait = _sections(_run('plan', job, '--slots', '3').stdout)
    assert 'WP-001' in dispatch and 'WP-002' not in dispatch
    assert dispatch.count('WP-') == 1
    assert 'no free slot' in wait
    dispatch, wait = _sections(
        _run('plan', job, '--slots', '3', '--separate-worktrees').stdout)
    for wp in ('WP-001', 'WP-002', 'WP-003'):
        assert wp in dispatch
    assert wait.strip() == '- none'


def test_reconcile_returns_file_moves_running_to_verify(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    (job / 'returns').mkdir()
    (job / 'returns' / 'WP-001.md').write_text('return\n', encoding='utf-8')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == 'OK'
    assert _rows(job)['WP-001'][1] == 'VERIFY'


def test_reconcile_verified_line_no_longer_closes(tmp_path):
    # Bypass B1 fixed: a VERIFIED line in STATE.md no longer closes anything.
    # The real reconcile behavior stays: a Return file moves RUNNING -> VERIFY,
    # and DONE comes only from `accept`.
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    (job / 'returns').mkdir()
    (job / 'returns' / 'WP-001.md').write_text('return\n', encoding='utf-8')
    (job / 'STATE.md').write_text('# STATE\nVERIFIED: WP-001 evidence/x\n',
                                  encoding='utf-8')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rows(job)['WP-001'][1] == 'VERIFY'


def test_invalid_transitions_rejected_board_unchanged(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    before = (job / 'BOARD.md').read_text(encoding='utf-8')
    for target in ('DONE', 'READY'):
        proc = _run('transition', job, 'WP-001', target)
        assert proc.returncode != 0
        assert proc.stderr.strip()
        assert (job / 'BOARD.md').read_text(encoding='utf-8') == before
    assert _rows(job)['WP-001'][1] == 'TODO'


def test_transition_owner_rotation_and_reject_attempt(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING', '--owner', 'lane-a').returncode == 0
    proc = _run('transition', job, 'WP-001', 'RUNNING', '--owner', 'lane-b')
    assert proc.returncode == 0, proc.stderr
    row = _rows(job)['WP-001']
    assert row[1] == 'RUNNING' and row[5] == 'lane-b' and row[6] == '1'  # 1 dispatch, owner rotated
    assert _run('transition', job, 'WP-001', 'VERIFY').returncode == 0
    assert _run('transition', job, 'WP-001', 'TODO').returncode == 0
    row = _rows(job)['WP-001']
    assert row[1] == 'TODO' and row[6] == '1'  # dispatch-counted: 1 dispatch so far


def test_cycle_flagged_on_init(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', deps='WP-002', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', deps='WP-001', may=('src/b.py',), gate='python gate2.py')
    proc = _run('init', job)
    assert proc.returncode == 1
    assert 'FLAG' in proc.stdout and 'cycle' in proc.stdout
    assert 'WP-001' in proc.stdout and 'WP-002' in proc.stdout
    rows = _rows(job)
    assert rows['WP-001'][2] == '-' and rows['WP-002'][2] == '-'


def test_missing_dependency_flagged_on_init(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', deps='WP-099')
    proc = _run('init', job)
    assert proc.returncode == 1
    assert 'FLAG WP-001: missing dependency WP-099' in proc.stdout
    assert _rows(job)['WP-001'][2] == '-'


def test_frozen_overlap_flagged_on_init(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('docs/spec.md',))
    proc = _run('init', job, '--frozen', 'docs/')
    assert proc.returncode == 1
    assert 'FLAG WP-001: frozen overlap docs/spec.md' in proc.stdout


def test_missing_board_and_unknown_wp_exit_2(tmp_path):
    job = tmp_path / 'job'
    assert _run('init', job).returncode == 2
    assert _run('reconcile', job).returncode == 2
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 2
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-099', 'RUNNING').returncode == 2


def test_duplicate_wp_flagged(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    (job / 'tickets' / 'copy.md').write_text(
        (job / 'tickets' / 'WP-001.md').read_text(encoding='utf-8'), encoding='utf-8')
    proc = _run('init', job)
    assert proc.returncode == 1
    assert 'duplicate WP' in proc.stdout
    assert list(_rows(job)) == ['WP-001']


def test_plan_blocked_attempt_cap_and_verify_capacity(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', may=('src/b.py',), gate='python gate2.py')
    _ticket(job, 'WP-003', may=('src/c.py',), gate='python gate3.py')
    _ticket(job, 'WP-004', may=('src/d.py',), gate='python gate4.py')
    _init(job)
    assert _run('transition', job, 'WP-001', 'BLOCKED').returncode == 0
    # dispatch-counted attempts: 2 real dispatches => cap reached
    assert _run('transition', job, 'WP-002', 'RUNNING').returncode == 0
    assert _run('transition', job, 'WP-002', 'TODO').returncode == 0
    assert _run('transition', job, 'WP-002', 'RUNNING').returncode == 0
    assert _run('transition', job, 'WP-002', 'TODO').returncode == 0
    assert _run('transition', job, 'WP-004', 'RUNNING').returncode == 0
    assert _run('transition', job, 'WP-004', 'VERIFY').returncode == 0
    proc = _run('plan', job, '--slots', '3', '--separate-worktrees',
                '--verify-slots', '1')
    dispatch, wait = _sections(proc.stdout)
    assert dispatch.strip() == '- none'
    assert 'WP-001: blocked' in wait
    assert 'attempt cap reached (2/2)' in wait
    assert 'verify capacity full' in wait


def test_reconcile_new_and_missing_ticket(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py')
    _ticket(job, 'WP-002', may=('src/a.py',), gate='python gate2.py')
    _init(job)
    (job / 'tickets' / 'WP-002.md').unlink()
    (job / 'PLAN.md').unlink(missing_ok=True)  # gate fixture PLAN would mask missing-ticket
    _ticket(job, 'WP-003', may=('src/c.py',), gate='python gate3.py')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'FLAG WP-002: missing ticket' in proc.stdout
    rows = _rows(job)
    assert rows['WP-002'][2] == '-' and 'WP-001' in rows['WP-002'][4]  # old conflicts kept
    assert rows['WP-003'][1] == 'TODO' and rows['WP-003'][2] == '1'


def test_stale_running_flagged_status_unchanged(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    _set_cell(job, 'WP-001', 7, '2000-01-01T00:00:00Z')
    proc = _run('reconcile', job, '--stale-minutes', '60')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'FLAG WP-001: stale RUNNING' in proc.stdout
    assert _rows(job)['WP-001'][1] == 'RUNNING'


def _two_wp_specs():
    return [
        dict(wp='WP-001', may=('src/a.py',), gate='python gate1.py', checks=('C-01',)),
        dict(wp='WP-002', may=('src/b.py',), gate='python gate2.py', checks=('C-02',)),
    ]


def test_plan_init_creates_all_rows_missing(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    proc = _run('init', job, '--plan', plan)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (job / 'BOARD.md').read_text(encoding='utf-8').splitlines()[0] == HEADER
    rows = _rows(job)
    assert list(rows) == ['WP-001', 'WP-002']
    assert not (job / 'tickets').exists()
    for wp in rows:
        assert rows[wp][1] == 'TODO' and rows[wp][9] == 'MISSING' and rows[wp][6] == '0'
        assert rows[wp][2] == '1' and rows[wp][3] == '-'  # wave, depends (parallel)


def test_plan_init_existing_matching_ticket_linted(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('init', job, '--plan', plan)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = _rows(job)
    assert rows['WP-001'][9] == 'LINTED' and rows['WP-002'][9] == 'MISSING'


def test_plan_first_ticket_dispatches_later_split_pending(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    assert proc.returncode == 0, proc.stderr
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' in dispatch
    assert 'split-pending (Ticket MISSING)' in wait and 'WP-002' in wait


def test_stale_on_may_touch_drift_not_dispatched(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/other.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rows(job)['WP-001'][9] == 'STALE'
    assert 'FLAG WP-001: stale ticket (Ticket STALE)' in proc.stdout
    proc = _run('plan', job, '--slots', '2', '--separate-worktrees')
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-001' not in dispatch
    assert 'split-pending (Ticket STALE)' in wait


def test_plan_lint_failures_write_no_board(tmp_path):
    base = [dict(wp='WP-001', may=('src/a.py',), gate='python gate1.py', checks=('C-01',)),
            dict(wp='WP-002', deps='WP-001', may=('src/b.py',), gate='python gate2.py', checks=('C-02',))]
    cases = [
        ('cycle', [dict(base[0], deps='WP-002'), dict(base[1], deps='WP-001')], {}, 'cycle'),
        ('missing_dep', [dict(base[0], deps='WP-099')], {}, 'missing dependency WP-099'),
        ('missing_may', [dict(base[0], may=())], {}, 'missing May touch'),
        ('frozen_overlap', [dict(base[0], may=('docs/spec.md',))], {'frozen': 'docs/'}, 'frozen overlap'),
        ('missing_gate', [dict(base[0], gate=None)], {}, 'missing Gate'),
        ('missing_goal', [dict(base[0], goal='')], {}, 'missing Goal'),
        ('long_goal', [dict(base[0], goal='x' * 241)], {}, 'Goal too long'),
        ('dup_check', [base[0], dict(base[1], checks=('C-01',))], {}, 'duplicate Check'),
    ]
    for name, specs, kwargs, expect in cases:
        job = tmp_path / name / 'job'
        plan = _write_plan(job, _plan_text(specs, **kwargs))
        proc = _run('init', job, '--plan', plan)
        assert proc.returncode == 1, (name, proc.stdout, proc.stderr)
        assert 'FLAG' in proc.stdout and expect in proc.stdout, (name, proc.stdout)
        assert not (job / 'BOARD.md').exists(), name


def test_split_pending_flag_only_when_deps_done(tmp_path):
    job = tmp_path / 'job'
    specs = [dict(wp='WP-001', may=('src/a.py',), gate='python gate1.py', checks=('C-01',)),
             dict(wp='WP-002', deps='WP-001', may=('src/b.py',), gate='python gate2.py', checks=('C-02',))]
    plan = _write_plan(job, _plan_text(specs))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'split-pending' not in proc.stdout
    assert _rows(job)['WP-002'][9] == 'MISSING'
    # The dependency must be DONE (accept-only world: a VERIFIED line no
    # longer closes it); a DONE row is what split-pending waits on.
    # Phase 2: state comes from the log, so record an accepted event.
    sys.path.insert(0, str(ROOT / 'scripts'))
    import store as _store
    _store.append(job, {'type': 'accepted', 'wp': 'WP-001', 'ts': '2026-01-01T00:00:00Z'})
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'FLAG WP-002: split-pending: missing ticket (Ticket MISSING)' in proc.stdout
    assert _rows(job)['WP-001'][1] == 'DONE'


def test_close_check_partial_then_done_then_extra(tmp_path):
    job = tmp_path / 'job'
    specs = [dict(wp='WP-001', may=('src/a.py', 'gate1.py'), gate='python gate1.py',
                  checks=('C-01',))]
    plan = _write_plan(job, _plan_text(specs))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py', 'gate1.py'), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode == 1, proc.stdout
    # A VERIFIED line alone no longer closes anything (bypass B1): without a
    # dispatched package and an accepted event the board stays open.
    (job / 'STATE.md').write_text('VERIFIED: WP-001 evidence/x\n', encoding='utf-8')
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode == 1, proc.stdout
    assert _rows(job)['WP-001'][1] != 'DONE'
    # The VERIFIED rewrite above replaced STATE.md, wiping the goal confirmation;
    # re-confirm so the transition RUNNING goal gate passes (B1 asserts already ran).
    _confirm_goal(job)
    # The only path to DONE: dispatch at base in a real repo, work on a
    # branch, Return, then `accept` — close-check re-proves and exits 0.
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'README.md').write_text('base\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    base = _git(repo, 'rev-parse', 'HEAD')
    _git(repo, 'checkout', '-q', '-b', 'work/wp-001')
    proc = _run('transition', job, 'WP-001', 'RUNNING', '--owner', 'b1',
                cwd=repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (repo / 'src').mkdir()
    (repo / 'src' / 'a.py').write_text('VALUE = 2\n', encoding='utf-8')
    (repo / 'gate1.py').write_text('import sys\nsys.exit(0)\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'work')
    head = _git(repo, 'rev-parse', 'HEAD')
    ret = job / 'returns' / 'WP-001.md'
    ret.parent.mkdir(parents=True, exist_ok=True)
    ret.write_text('\n'.join([
        '# Return WP-001', 'STATUS: PASS', 'Attempt: 1 of 2',
        f'Identity: branch=work/wp-001 base={base} head={head}',
        'Skills: unlazy=loaded ponytail=lite gsd=core:gsd-fast session=ses-test-fixture', 'Commits:',
        f'- {head} set VALUE to 2 and add gate', 'Gate: python gate1.py',
        'exit=0', '0 passed in 0.01s', 'Checks:',
        '- C-01: PASS python gate1.py exit=0', 'Files:', '- src/a.py',
        '- gate1.py', 'UNCHECKED: none',
        'Notes: gate red on base, green on head.']) + '\n', encoding='utf-8')
    proc = _run('accept', job, 'WP-001', cwd=repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rows(job)['WP-001'][1] == 'DONE' and _rows(job)['WP-001'][9] == 'LINTED'
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    _ticket(job, 'WP-099', may=('src/z.py',), gate='python gate9.py')
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode == 1, proc.stdout
    assert 'FLAG WP-099: extra ticket not in PLAN' in proc.stdout


def test_legacy_nine_column_board_padded_on_reconcile(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    path = job / 'BOARD.md'
    lines = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('| WP-001 |'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            line = '| ' + ' | '.join(cells[:9]) + ' |'  # legacy 9-column row
        elif line.startswith('| WP |'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            line = '| ' + ' | '.join(cells[:9]) + ' |'
        lines.append(line)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert path.read_text(encoding='utf-8').splitlines()[0] == HEADER
    assert _rows(job)['WP-001'][9] == 'LINTED'


def test_old_ticket_dir_init_ticket_column(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _rows(job)['WP-001'][9] == 'LINTED'
    job2 = tmp_path / 'job2'
    _ticket(job2, 'WP-001', gate=None)
    proc = _run('init', job2)
    assert proc.returncode == 1 and 'missing Gate' in proc.stdout
    assert _rows(job2)['WP-001'][9] == 'STALE'

def test_ticket_goal_missing_or_drifted_stale(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1', goal='different goal')
    proc = _run('reconcile', job)
    assert _rows(job)['WP-001'][9] == 'STALE'
    disp = _run('plan', job, '--slots', '1', '--separate-worktrees').stdout
    assert 'WP-001' not in disp.split('WAIT:')[0]
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1', goal=None)
    proc = _run('reconcile', job)
    assert _rows(job)['WP-001'][9] == 'STALE'

def test_amendment_running_and_verify_edited_ticket_flagged_stale(tmp_path):
    for target_status in ('RUNNING', 'VERIFY'):
        job = tmp_path / target_status.lower() / 'job'
        plan = _write_plan(job, _plan_text(_two_wp_specs()))
        _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
                checks=['C-01'], plan_rev='r1')
        assert _run('init', job, '--plan', plan).returncode == 0
        assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
        if target_status == 'VERIFY':
            assert _run('transition', job, 'WP-001', 'VERIFY').returncode == 0
        before = _rows(job)['WP-001']
        _ticket(job, 'WP-001', may=('src/other.py',), gate='python gate1.py',
                checks=['C-01'], plan_rev='r1')
        proc = _run('reconcile', job)
        assert 'FLAG WP-001: stale ticket (Ticket STALE)' in proc.stdout
        row = _rows(job)['WP-001']
        assert row[1] == target_status and row[9] == 'STALE'
        assert row[2] == before[2] and row[3] == before[3] and row[4] == before[4]


def test_amendment_done_never_rewritten(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    assert _run('init', job, '--plan', plan).returncode == 0
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    assert _run('transition', job, 'WP-001', 'VERIFY').returncode == 0
    # DONE is no longer a manual transition (bypass B2); what the test proves
    # is that an already-DONE row survives a ticket amendment untouched.
    # Phase 2: state comes from the log, so record an accepted event.
    sys.path.insert(0, str(ROOT / 'scripts'))
    import store as _store
    _store.append(job, {'type': 'accepted', 'wp': 'WP-001', 'ts': '2026-01-01T00:00:00Z'})
    proc = _run('reconcile', job)  # refresh board view from log
    assert proc.returncode == 0, proc.stdout + proc.stderr
    before = _rows(job)['WP-001']
    assert before[1] == 'DONE'
    _ticket(job, 'WP-001', deps='WP-002', may=('src/other.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    proc = _run('reconcile', job)
    assert 'FLAG WP-001: stale ticket on DONE WP (Ticket STALE)' in proc.stdout
    row = _rows(job)['WP-001']
    assert row[1] == 'DONE' and row[2] == before[2] and row[3] == before[3] and row[4] == before[4]


def test_plan_lint_missing_goal_milestone_or_design_anchors(tmp_path):
    for drop, expect in (('Goal milestone:', 'missing Goal milestone'),
                         ('Design anchors:', 'missing Design anchors')):
        job = tmp_path / expect.replace(' ', '_') / 'job'
        kept = [l for l in _plan_text(_two_wp_specs()).splitlines() if not l.startswith(drop)]
        plan = _write_plan(job, '\n'.join(kept) + '\n')
        proc = _run('init', job, '--plan', plan)
        assert proc.returncode == 1, (expect, proc.stdout)
        assert expect in proc.stdout
        assert not (job / 'BOARD.md').exists()


def test_goal_one_char_drift_and_retry_same_goal_linted(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1', goal='goal texu')
    proc = _run('reconcile', job)
    assert _rows(job)['WP-001'][9] == 'STALE'
    disp = _run('plan', job, '--slots', '1', '--separate-worktrees').stdout
    assert 'WP-001' not in disp.split('WAIT:')[0]
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1', goal='goal text')
    proc = _run('reconcile', job)
    assert _rows(job)['WP-001'][9] == 'LINTED'


def test_plan_owned_fields_drift_stale(tmp_path):
    variants = [dict(deps='WP-002'), dict(gate='python other.py'),
                dict(checks=['C-99']), dict(goal='other goal')]
    for n, over in enumerate(variants):
        job = tmp_path / f'v{n}' / 'job'
        plan = _write_plan(job, _plan_text(_two_wp_specs()))
        assert _run('init', job, '--plan', plan).returncode == 0
        kw = dict(may=('src/a.py',), gate='python gate1.py', checks=['C-01'], plan_rev='r1')
        kw.update(over)
        _ticket(job, 'WP-001', **kw)
        _run('reconcile', job)
        assert _rows(job)['WP-001'][9] == 'STALE', over


def test_pi_absent_core_flow_dispatches(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, 'WP-001', may=('src/a.py',), gate='python gate1.py',
            checks=['C-01'], plan_rev='r1')
    assert _run('reconcile', job).returncode == 0
    out = _run('plan', job, '--slots', '1', '--separate-worktrees').stdout
    assert 'WP-001' in out.split('WAIT:')[0]


def _strip_goal_confirmation(job):
    state = job / 'STATE.md'
    kept = [l for l in state.read_text(encoding='utf-8').splitlines()
            if not l.startswith('Goal confirmed')]
    state.write_text(('\n'.join(kept) + '\n') if kept else '# STATE\n',
                     encoding='utf-8')


def _write_state_updated(job, stamp):
    (job / 'STATE.md').write_text(f'# STATE\nUpdated: {stamp}\n', encoding='utf-8')


def _fresh_stamp():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def test_confirm_goal_happy_hash_and_drift_on_request_plan_and_intent(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    proc = _run('confirm-goal', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    expected_goal = hashlib.sha256(
        (job / 'GOAL-REQUEST.md').read_bytes() + b'\n'
        + '\n'.join(_GOAL_LINES).encode('utf-8') + b'\n'
        + (job / 'INTENT.md').read_bytes()).hexdigest()
    expected_plan = hashlib.sha256((job / 'PLAN.md').read_bytes()).hexdigest()
    assert proc.stdout.strip() == f'GOAL CONFIRMED goal={expected_goal[:12]} plan={expected_plan[:12]}'
    state = (job / 'STATE.md').read_text(encoding='utf-8')
    assert f'goal={expected_goal}' in state
    assert f'plan={expected_plan}' in state
    assert 'Goal confirmed at: ' in state
    assert 'declared by muse' in state
    req = job / 'GOAL-REQUEST.md'
    req.write_text(req.read_text(encoding='utf-8') + 'drift\n', encoding='utf-8')
    proc = _run('plan', job, '--slots', '1')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr and 'DISPATCH' not in proc.stdout
    assert _run('confirm-goal', job).returncode == 0
    assert _run('plan', job, '--slots', '1').returncode == 0
    plan = job / 'PLAN.md'
    plan.write_text(plan.read_text(encoding='utf-8').replace(
        'Done means: the thing works and the tests pass',
        'Done means: the thing works and the tests pass.'), encoding='utf-8')
    proc = _run('plan', job, '--slots', '1')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr and 'DISPATCH' not in proc.stdout

    _confirm_goal(job)
    intent = job / 'INTENT.md'
    intent.write_text(intent.read_text(encoding='utf-8') + 'New gate.\n', encoding='utf-8')
    proc = _run('plan', job, '--slots', '1')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'goal hash mismatch' in proc.stderr and 'DISPATCH' not in proc.stdout


def test_confirm_goal_twice_single_by_line_and_drift_refused(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    expected_goal = hashlib.sha256(
        (job / 'GOAL-REQUEST.md').read_bytes() + b'\n'
        + '\n'.join(_GOAL_LINES).encode('utf-8') + b'\n'
        + (job / 'INTENT.md').read_bytes()).hexdigest()
    expected_plan = hashlib.sha256((job / 'PLAN.md').read_bytes()).hexdigest()
    for _ in range(2):
        proc = _run('confirm-goal', job)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    state = (job / 'STATE.md').read_text(encoding='utf-8')
    by_lines = [l for l in state.splitlines()
                if l.strip().startswith('Goal confirmed by:')]
    assert by_lines == ['Goal confirmed by: muse']
    assert f'goal={expected_goal}' in state
    assert f'plan={expected_plan}' in state
    assert 'Goal confirmed at: ' in state
    req = job / 'GOAL-REQUEST.md'
    req.write_text(req.read_text(encoding='utf-8') + 'drift\n', encoding='utf-8')
    proc = _run('plan', job, '--slots', '1')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr and 'DISPATCH' not in proc.stdout


def test_plan_refuses_missing_request_unconfirmed_and_drifted(tmp_path):
    for name in ('missing-request', 'unconfirmed', 'drifted'):
        job = tmp_path / name / 'job'
        _ticket(job, 'WP-001')
        _init(job)
        if name == 'missing-request':
            (job / 'GOAL-REQUEST.md').unlink()
        elif name == 'unconfirmed':
            _strip_goal_confirmation(job)
        else:
            req = job / 'GOAL-REQUEST.md'
            req.write_text(req.read_text(encoding='utf-8') + 'drift\n',
                           encoding='utf-8')
        proc = _run('plan', job, '--slots', '1')
        assert proc.returncode == 2, (name, proc.stdout, proc.stderr)
        assert 'GOAL GATE:' in proc.stderr and 'DISPATCH' not in proc.stdout, name


def test_init_plan_refuses_unconfirmed_goal(tmp_path):
    job = tmp_path / 'job'
    plan = _write_plan(job, _plan_text(_two_wp_specs()))
    _strip_goal_confirmation(job)
    proc = _run('init', job, '--plan', plan)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr
    assert not (job / 'BOARD.md').exists()


def test_transition_running_refuses_but_blocked_ungated(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    _strip_goal_confirmation(job)
    proc = _run('transition', job, 'WP-001', 'RUNNING')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr
    assert _rows(job)['WP-001'][1] == 'TODO'
    proc = _run('transition', job, 'WP-001', 'BLOCKED')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rows(job)['WP-001'][1] == 'BLOCKED'


def test_confirm_goal_refuses_missing_not_count_and_placeholder(tmp_path):
    for name, expect in (('missing', 'Not-count example'), ('placeholder', 'Goal')):
        job = tmp_path / name / 'job'
        job.mkdir(parents=True)
        _write_goal_request(job)
        text = _plan_text(_two_wp_specs())
        if name == 'missing':
            text = '\n'.join(l for l in text.splitlines()
                             if not l.startswith('Not-count example:')) + '\n'
        else:
            text = text.replace('Goal: ship the thing', 'Goal: <one line>')
        (job / 'PLAN.md').write_text(text, encoding='utf-8')
        proc = _run('confirm-goal', job)
        assert proc.returncode == 2, (name, proc.stdout, proc.stderr)
        assert 'GOAL GATE:' in proc.stderr and expect in proc.stderr, name
        assert not (job / 'STATE.md').exists(), name


def test_reconcile_supervision_lost_fresh_and_old_without_running(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    _write_state_updated(job, '2000-01-01T00:00:00Z')
    proc = _run('reconcile', job)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert ('SUPERVISION LOST: RUNNING work with heartbeat older than 30m '
            '(STATE 2000-01-01T00:00:00Z)') in proc.stdout
    row = _rows(job)['WP-001']
    assert (row[1], row[5], row[6], row[8]) == ('TODO', '-', '1', 'supervision lost')
    _confirm_goal(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    _write_state_updated(job, _fresh_stamp())
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'SUPERVISION LOST' not in proc.stdout
    assert _rows(job)['WP-001'][1] == 'RUNNING'
    (job / 'STATE.md').write_text('# STATE\n', encoding='utf-8')  # fresh, no stamp
    proc = _run('reconcile', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rows(job)['WP-001'][1] == 'RUNNING'
    job2 = tmp_path / 'job2'
    _ticket(job2, 'WP-001')
    _init(job2)
    _write_state_updated(job2, '2000-01-01T00:00:00Z')
    proc = _run('reconcile', job2)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'SUPERVISION LOST' not in proc.stdout


def test_status_lost_fresh_and_board_unchanged(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    assert _run('transition', job, 'WP-001', 'RUNNING').returncode == 0
    before = (job / 'BOARD.md').read_bytes()
    _write_state_updated(job, '2000-01-01T00:00:00Z')
    proc = _run('status', job)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert '| WP-001 | RUNNING |' in proc.stdout
    assert ('SUPERVISION LOST: RUNNING work with heartbeat older than 30m '
            '(STATE 2000-01-01T00:00:00Z)') in proc.stdout
    assert (job / 'BOARD.md').read_bytes() == before
    _write_state_updated(job, _fresh_stamp())
    proc = _run('status', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert '| WP-001 | RUNNING |' in proc.stdout
    assert 'SUPERVISION LOST' not in proc.stdout
    assert (job / 'BOARD.md').read_bytes() == before
    (job / 'STATE.md').unlink()
    proc = _run('status', job)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert '(STATE missing)' in proc.stdout
    assert (job / 'BOARD.md').read_bytes() == before


def test_transition_running_refused_on_predispatch_block(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _init(job)
    ticket = job / 'tickets' / 'WP-001.md'
    ticket.write_text(ticket.read_text(encoding='utf-8').replace(
        'Paid: no', 'Paid: yes'), encoding='utf-8')
    proc = _run('transition', job, 'WP-001', 'RUNNING')
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 'PREDISPATCH BLOCK:' in proc.stderr
    assert 'Paid=yes without Approval' in proc.stderr
    assert _rows(job)['WP-001'][1] == 'TODO'
    log = (job / 'predispatch.log').read_text(encoding='utf-8')
    assert 'ticket=WP-001' in log and 'decision=BLOCK' in log


def _load_store():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'store', ROOT / 'scripts' / 'store.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_store_interrupted_append_never_leaves_half_log(tmp_path):
    """B8 intent, adapted: kill a writer mid-append-sequence; the log must
    always be the old file or the new file, never half (atomic os.replace).

    The frozen B8 in tests/test_bypass_p1.py spawns its writer with a Python
    SyntaxError (a `for` compound statement after semicolon-separated simple
    statements is not valid Python in any version), so its child dies before
    touching the store and the test can never observe a writer. This test
    keeps the same mechanism check with a valid child program."""
    store = _load_store()
    random.seed(20261220)
    observed = 0
    for attempt in range(3):
        job = tmp_path / f'job{attempt}'
        job.mkdir()
        code = ('import sys\n'
                'sys.path.insert(0, sys.argv[1])\n'
                'import store\n'
                'for i in range(15):\n'
                "    store.append(sys.argv[2], {'n': i, 'blob': 'x' * 65536})\n")
        proc = subprocess.Popen(
            [sys.executable, '-c', code, str(ROOT / 'scripts'), str(job)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.time() + 15
        while not (job / 'events.jsonl').exists() and time.time() < deadline:
            time.sleep(0.01)
        time.sleep(random.uniform(0.0, 0.05))
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        proc.stderr.read()
        proc.stderr.close()
        ev = job / 'events.jsonl'
        if ev.exists():
            for line in ev.read_text(encoding='utf-8', errors='replace').splitlines():
                if line.strip():
                    json.loads(line)  # half-file would raise here
            assert store.verify(job) is True, (
                f'interrupted write left a broken (half) log on attempt {attempt}')
            observed += 1
    assert observed > 0, 'no writer was ever observed with events on disk'
