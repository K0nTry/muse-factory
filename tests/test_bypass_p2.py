"""Phase 2 bypass tests — the adversarial contract for one truth from the log.

FROZEN for Phase 2 builders — do not edit.

One CLI-level subprocess test per Phase 2 bypass row (plan: "Φάση 2: Μία
αλήθεια"). Every test FAILS on the base commit 6c73e44 because the bypass
SUCCEEDS today (or the mechanism does not exist yet), and every test must
PASS on the Phase 2 head without editing this file.

Rows (today -> after Phase 2):
1. RUNNING->TODO->RUNNING three times: allowed today; the 3rd dispatch is
   refused — every dispatch counts one, the cap is 2, and --attempt is gone.
2. `transition ... --attempt 0`: resets the attempt counter today; the
   option is abolished -> unknown option, exit 2.
3. Gate / Frozen / Allowed-paths drift after confirm-goal: passes today
   (the goal hash covers only goal lines); a plan-content drift is refused.
4. Note cell containing `|` with attempt 2: predispatch's row parser loses
   the row (ALLOW) while board.py enforces the cap — two readers, opposite
   answers; after Phase 2: one reader, the same answer everywhere.
5. Tampered old events.jsonl line: ignored today; exit 2 with the line
   number.

Fixtures live in pytest tmp_path only; nothing writes inside the repo.
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
PREDISPATCH = ROOT / 'scripts' / 'predispatch.py'
SCRIPTS = ROOT / 'scripts'
IDENTITY = ['-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgsign=false']
GOAL_REQUEST = ('Please set src/a.py VALUE to 2 so the gate passes; a '
                'comment-only change would not count as done.\n')
GOAL_WP = 'src/a.py exposes VALUE 2'
GOAL_LINES = [f'Goal: {GOAL_WP}',
              'Done means: the gate command passes on head',
              'Not-count example: a commit that only edits comments']
GATE_CMD = 'python -m pytest -q'
CHECK_TEXT = 'impl.VALUE == 2'

_RULES_SRC = (ROOT / 'templates' / 'ticket.md').read_text(encoding='utf-8')
_CANONICAL_RULES = _RULES_SRC[_RULES_SRC.index('\nRules:') + 1:].splitlines()


def _run(script, *args, cwd=None, timeout=90):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          cwd=cwd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout)


def _git(repo, *args):
    proc = subprocess.run(['git', *IDENTITY, *args], cwd=repo, capture_output=True,
                          text=True, encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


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


def _plan_text():
    return '\n'.join([
        '# PLAN',
        'Context: fixture job for the Phase 2 bypass tests.',
        'Plan rev: r1',
        'Goal milestone: M1',
        *GOAL_LINES,
        'Design anchors: docs/DESIGN.md#Architecture',
        'Architecture (ARCH): set VALUE to 2.',
        'Non-goals: none',
        'Allowed paths: src/',
        'Frozen: none',
        'Checks:',
        f'C-01: {CHECK_TEXT}',
        'Work packages:',
        '### WP-01: set value',
        'Milestone: M1',
        f'Goal: {GOAL_WP}',
        'Difficulty: S',
        'Depends on: none',
        'May touch:',
        '- src/a.py',
        'Tasks:',
        '1. do it',
        f'Gate: {GATE_CMD}',
        'Gate resource: none',
        'Checks:',
        f'C-01: {CHECK_TEXT}',
        'Paid calls planned: none',
    ]) + '\n'


def _ticket_text():
    lines = ['# WP-01: set value', f'Goal: {GOAL_WP}',
             'Outcome and Checks below are evidence against this Goal; they '
             'never replace it.', 'Milestone: M1', 'Plan rev: r1',
             'Difficulty: S', 'Harness: opencode', 'Lane: builder',
             'Model: opencode/muse-ember-1.1-free', 'Effort: max', 'Paid: no',
             'Approval: not-required', 'Depends on: none', 'May touch:',
             '- src/a.py', 'Context: set VALUE to 2 in src/a.py.', 'Tasks:',
             '1. do it', 'Checks:', f'- C-01: {CHECK_TEXT}',
             f'Gate: {GATE_CMD}', 'Gate resource: none',
             'Return: write returns/WP-01.md (do not commit it) and stop.']
    return '\n'.join(lines + _CANONICAL_RULES) + '\n'


def _gsd_trace(job, wp):
    """WP-03 fixture: recorded GSD load trace for builder-lane dispatches."""
    edir = Path(job) / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f'gsd-load-{wp}.txt').write_text(
        'GSD PROVEN skill=gsd-fast '
        'path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n', encoding='utf-8')


def _job(tmp_path, name='job'):
    """A fully valid, goal-confirmed, initialized job: PLAN + LINTED ticket +
    GOAL-REQUEST + INTENT + confirm-goal + init --plan. On base every gated
    command exits 0 here — the bypasses below are real, not fixture errors."""
    job = tmp_path / name
    job.mkdir(parents=True)
    (job / 'PLAN.md').write_text(_plan_text(), encoding='utf-8')
    (job / 'GOAL-REQUEST.md').write_text(GOAL_REQUEST, encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(
        encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{line}\n\nAgreed details.\n' for line in headings
                  if line.startswith('## ')), encoding='utf-8')
    tdir = job / 'tickets'
    tdir.mkdir()
    (tdir / 'WP-01.md').write_text(_ticket_text(), encoding='utf-8')
    _gsd_trace(job, 'WP-01')
    proc = _run(BOARD, 'confirm-goal', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    proc = _run(BOARD, 'init', '--plan', job / 'PLAN.md', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return job


def _repo(tmp_path, name='repo'):
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'README.md').write_text('fixture\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    return repo


def _import_store():
    """Load scripts/store.py (exists since Phase 1) to write real events."""
    path = SCRIPTS / 'store.py'
    if not path.exists():
        pytest.fail('mechanism missing on base: scripts/store.py does not '
                    'exist yet — without the events log there is nothing to '
                    'tamper with (row 5).')
    spec = importlib.util.spec_from_file_location('store_p2', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dispatch_section(out):
    lines = out.splitlines()
    if 'DISPATCH NOW:' not in lines:
        return ''
    i = lines.index('DISPATCH NOW:')
    j = lines.index('WAIT:') if 'WAIT:' in lines else len(lines)
    return '\n'.join(lines[i + 1:j])


# ---------------------------------------------------------------- bypass rows

def test_p2_1_third_dispatch_refused(tmp_path):
    """Row 1: RUNNING->TODO->RUNNING x3 — the 3rd dispatch must be refused.

    Today the state machine allows the cycle forever (every transition exits
    0), so the attempt cap of 2 is meaningless: dispatch 1 -> TODO -> 2 ->
    TODO -> 3 all run. After Phase 2 every dispatch counts one and the 3rd
    is refused."""
    job = _job(tmp_path)
    repo = _repo(tmp_path)
    for label, status in (('1st', 'RUNNING'), ('return', 'TODO'),
                          ('2nd', 'RUNNING'), ('return', 'TODO')):
        proc = _run(BOARD, 'transition', job, 'WP-01', status, cwd=repo)
        assert proc.returncode == 0, (
            f'row 1: {label} transition {status} must be allowed (cap is 2): '
            f'{proc.stdout} {proc.stderr}')
    proc = _run(BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=repo)
    assert proc.returncode != 0, (
        f'row 1 bypass succeeds today: RUNNING->TODO->RUNNING x3 accepted — '
        f'the 3rd dispatch exits {proc.returncode} (the cap is not enforced)')
    assert 'Traceback' not in proc.stderr
    assert _rows(job)['WP-01'][1] == 'TODO', (
        f'row 1: the refused 3rd dispatch must leave the row TODO, got '
        f'{_rows(job)["WP-01"][1]}')


def test_p2_2_attempt_option_abolished(tmp_path):
    """Row 2: `--attempt` is abolished — unknown option, exit 2.

    Today `transition ... --attempt 0` is accepted and resets the attempt
    counter (C2). After Phase 2 argparse must refuse the option with exit 2."""
    job = _job(tmp_path)
    proc = _run(BOARD, 'transition', job, 'WP-01', 'RUNNING', '--attempt', '0',
                cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 2, (
        f'row 2 bypass succeeds today: --attempt 0 is accepted (exit '
        f'{proc.returncode}) — the attempt counter is resettable; the option '
        f'must be abolished with an unknown-option exit 2: {out.strip()!r}')
    assert '--attempt' in out
    assert 'Traceback' not in proc.stderr
    assert _rows(job)['WP-01'][1] != 'RUNNING', (
        'row 2: the abolished option must not run the transition at all')


def test_p2_3_plan_drift_after_confirm_refused(tmp_path):
    """Row 3: Gate / Frozen / Allowed-paths drift after confirm-goal refused.

    Today the goal hash covers only GOAL-REQUEST + goal lines + INTENT, so
    editing the PLAN's Gate, Frozen or Allowed paths after confirmation
    passes every gate (B5). After Phase 2 the plan hash covers the whole
    PLAN and the drift is refused."""
    job = _job(tmp_path)
    original = _plan_text()
    assert (job / 'PLAN.md').read_text(encoding='utf-8') == original
    for kind, old, new in (
            ('Gate', f'Gate: {GATE_CMD}',
             'Gate: python -m pytest -q tests/test_value.py'),
            ('Frozen', 'Frozen: none', 'Frozen: docs/arch.md'),
            ('Allowed paths', 'Allowed paths: src/',
             'Allowed paths: src/, docs/, other/')):
        assert old in original, f'fixture drift: {kind!r} line not found'
        drifted = original.replace(old, new, 1)
        assert drifted != original
        (job / 'PLAN.md').write_text(drifted, encoding='utf-8')
        proc = _run(BOARD, 'plan', job, '--slots', '1', cwd=tmp_path)
        out = proc.stdout + proc.stderr
        assert proc.returncode == 2, (
            f'row 3 ({kind}) bypass succeeds today: plan content drift after '
            f'confirm-goal passes (plan exit {proc.returncode}): '
            f'{out.strip()!r}')
        assert 'Traceback' not in proc.stderr
        assert 'drift' in out.lower() or 'confirm' in out.lower(), (
            f'row 3 ({kind}): the refusal must name drift/re-confirmation: '
            f'{out.strip()!r}')


def test_p2_4_pipe_note_same_answer_everywhere(tmp_path):
    """Row 4: note cell with `|` + attempt 2 — one reader, same answer.

    predispatch._board_rows keeps only rows with exactly 10 cells, so a note
    containing a pipe hides the row: the attempt cap is not seen and
    predispatch ALLOWs, while board.py (which re-joins the cells) enforces
    the cap — two readers, opposite decisions (C6). After Phase 2 one reader
    feeds every decision: both commands must give the same answer."""
    job = _job(tmp_path)
    _set_cell(job, 'WP-01', 6, '2')            # Attempt
    _set_cell(job, 'WP-01', 8, 'retry|again')  # Note with a pipe
    plan_proc = _run(BOARD, 'plan', job, '--slots', '1', cwd=tmp_path)
    assert 'DISPATCH NOW:' in plan_proc.stdout, plan_proc.stdout
    plan_dispatches = any(
        line.strip().startswith('- WP-01')
        for line in _dispatch_section(plan_proc.stdout).splitlines())
    pre = _run(PREDISPATCH, job, 'WP-01', cwd=tmp_path)
    pre_allows = pre.returncode == 0
    assert plan_dispatches == pre_allows, (
        f'row 4 bypass succeeds today: two readers disagree about WP-01 — '
        f'board.py plan {"dispatches" if plan_dispatches else "holds"} it '
        f'(attempt cap) while predispatch.py '
        f'{"ALLOWs" if pre_allows else "BLOCKs"} (the pipe note hides the '
        f'row); both must give the same answer. '
        f'plan: {plan_proc.stdout.strip()!r} / predispatch: '
        f'{(pre.stdout + pre.stderr).strip()!r}')


def test_p2_5_tampered_log_line_exits_2_with_line_number(tmp_path):
    """Row 5: tampered old events.jsonl line — exit 2 with the line number.

    Today no deciding command verifies the log before acting (store.verify
    exists but only accept/close-check consult it), so a tampered old line
    goes unnoticed while state is computed from the board text. After
    Phase 2 state comes only from the log: a broken chain must exit 2 and
    name the line."""
    job = _job(tmp_path)
    store = _import_store()
    for i in range(3):
        store.append(job, {'type': 'dispatched', 'wp': 'WP-01', 'n': i})
    log = job / 'events.jsonl'
    lines = log.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 3
    # Tamper an OLD line (line 2 of 3): invalid JSON, unambiguous detection.
    lines[1] = '{"type":"dispatched","wp":"WP-01",BROKEN'
    log.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    proc = _run(BOARD, 'plan', job, '--slots', '1', cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 2, (
        f'row 5 bypass succeeds today: a tampered old log line is ignored — '
        f'plan exits {proc.returncode} and decides from the board text '
        f'(no command verifies events.jsonl before deciding): {out.strip()!r}')
    assert 'Traceback' not in proc.stderr
    assert (re.search(r'(?i)\bline\b\D{0,8}\b2\b', out)
            or re.search(r'events\.jsonl[:\s#]*2\b', out)), (
        f'row 5: the refusal must carry the tampered line number (2): '
        f'{out.strip()!r}')
