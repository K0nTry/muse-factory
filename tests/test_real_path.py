"""The real happy path, end to end — the one journey no test covers on base.

FROZEN for Phase 1 builders — do not edit.

confirm-goal -> board init -> ticket lint -> predispatch -> transition RUNNING
-> builder commit -> Return -> board accept -> close-check exits 0.

CLI-level, against a real git repo in tmp_path (git init, real commits) and
real ticket/Return files in the repo's documented shapes. On base (ca25ba1)
this FAILS at the accept step: board.py has no `accept` command, so DONE has
no mechanical path — today the only way to DONE is a hand-written VERIFIED
line or a manual transition (bypass rows B1/B2 in tests/test_bypass_p1.py).
On head it must pass end to end: `board.py accept <job> <WP>` verifies the
dispatch (ticket hash, git-derived head, May-touch scope, Return, red-green
Gate), writes the accepted event, moves the row to DONE, saves gate output
under evidence/, and `reconcile --close-check` exits 0.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
BOARD = SCRIPTS / 'board.py'
IDENTITY = ['-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgsign=false']

GOAL_REQUEST = ('Please set impl.VALUE to 2 so the gate passes; a comment-only '
                'change would not count as done.\n')
GOAL_LINES = ['Goal: impl.py exposes VALUE 2',
              'Done means: the gate command passes on head',
              'Not-count example: a commit that only edits comments']
CHECK_TEXT = 'impl.VALUE == 2'
# Same quoting form as tests/test_gate.py test_cli_quoted_shell: one shell
# string, interpreter path quoted — proven to work through gate.py on Windows.
GATE_CMD = (f'"{sys.executable}" -c '
            '"import impl, sys; sys.exit(0 if impl.VALUE == 2 else 1)"')
BRANCH = 'work/wp-01'

_RULES_SRC = (ROOT / 'templates' / 'ticket.md').read_text(encoding='utf-8')
_CANONICAL_RULES = _RULES_SRC[_RULES_SRC.index('\nRules:') + 1:].splitlines()


def _run(script, *args, cwd=None, timeout=180):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          cwd=cwd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout)


def _out(proc):
    return proc.stdout + proc.stderr


def _git(repo, *args):
    proc = subprocess.run(['git', *IDENTITY, *args], cwd=repo, capture_output=True,
                          text=True, encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _commit(repo, message):
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', message)
    return _git(repo, 'rev-parse', 'HEAD')


def _rows(job):
    out = {}
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) == 10 and cells[0].startswith('WP-'):
            out[cells[0]] = cells
    return out


def _plan_text():
    return '\n'.join([
        '# PLAN',
        'Context: temp target, real path.',
        'Plan rev: r1',
        'Goal milestone: M1',
        *GOAL_LINES,
        'Design anchors: docs/DESIGN.md#Architecture',
        'Architecture (ARCH): set VALUE to 2 in impl.py.',
        'Non-goals: none',
        'Allowed paths: impl.py',
        'Frozen: none',
        'Checks:',
        f'C-01: {CHECK_TEXT}',
        'Work packages:',
        '### WP-01: set value',
        'Milestone: M1',
        'Goal: impl.py exposes VALUE 2',
        'Difficulty: S',
        'Depends on: none',
        'May touch:',
        '- impl.py',
        'Tasks:',
        '1. set VALUE to 2',
        'Gate: ' + GATE_CMD,
        'Gate resource: none',
        'Checks:',
        f'C-01: {CHECK_TEXT}',
        'Paid calls planned: none',
    ]) + '\n'


def _gsd_trace(job, wp):
    """WP-03 fixture: recorded GSD load trace for the builder lane."""
    edir = Path(job) / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f'gsd-load-{wp}.txt').write_text(
        'GSD PROVEN skill=gsd-fast '
        'path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n', encoding='utf-8')


def _ticket_text():
    lines = ['# WP-01: set value', 'Goal: impl.py exposes VALUE 2',
             'Outcome and Checks below are evidence against this Goal; they '
             'never replace it.', 'Milestone: M1', 'Plan rev: r1',
             'Difficulty: S', 'Harness: opencode', 'Lane: builder',
             'Model: opencode/muse-ember-1.1-free', 'Effort: max', 'Paid: no',
             'Approval: not-required', 'Depends on: none', 'May touch:',
             '- impl.py', 'Context: set VALUE to 2 in impl.py.', 'Tasks:',
             '1. set VALUE to 2', 'Checks:', f'- C-01: {CHECK_TEXT}',
             'Gate: ' + GATE_CMD, 'Gate resource: none',
             'Return: write returns/WP-01.md (do not commit it) and stop.']
    return '\n'.join(lines + _CANONICAL_RULES) + '\n'


def _return_text(base, head, gate_output):
    """Return in the documented shape: one `exit=` line in the Gate block,
    then the real last lines of the Gate command's own output."""
    lines = ['# Return WP-01', 'STATUS: PASS', 'Attempt: 1 of 2',
             f'Identity: branch={BRANCH} base={base} head={head}',
             'Skills: unlazy=loaded ponytail=lite gsd=core:gsd-fast session=ses-test-fixture',
             'Commits:', f'- {head} set impl.VALUE to 2',
             f'Gate: {GATE_CMD}', 'exit=0', *gate_output,
             'Checks:', f'- C-01: PASS {GATE_CMD} exit=0', 'Files:', '- impl.py',
             'UNCHECKED: none', 'Notes: gate red on base, green on head.']
    return '\n'.join(lines) + '\n'


def test_real_happy_path_confirm_to_close_check(tmp_path):
    job = tmp_path / 'runs' / 'job1'
    job.mkdir(parents=True)
    plan = job / 'PLAN.md'
    plan.write_text(_plan_text(), encoding='utf-8')
    (job / 'GOAL-REQUEST.md').write_text(GOAL_REQUEST, encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(
        encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{line}\n\nAgreed details.\n' for line in headings
                  if line.startswith('## ')), encoding='utf-8')

    # 1. Muse records the owner's goal confirmation.
    proc = _run(BOARD, 'confirm-goal', job)
    assert proc.returncode == 0, _out(proc)
    assert 'GOAL CONFIRMED' in proc.stdout

    # 2. Board init from the locked plan (streaming split: rows TODO/MISSING).
    proc = _run(BOARD, 'init', '--plan', plan, job)
    assert proc.returncode == 0, _out(proc)
    assert (job / 'BOARD.md').is_file()

    # 3. Ticket split, reconcile to LINTED, ticket lint, predispatch.
    tickets = job / 'tickets'
    tickets.mkdir(parents=True, exist_ok=True)
    ticket = tickets / 'WP-01.md'
    ticket.write_text(_ticket_text(), encoding='utf-8')
    _gsd_trace(job, 'WP-01')
    proc = _run(BOARD, 'reconcile', job)
    assert proc.returncode == 0, _out(proc)
    assert _rows(job)['WP-01'][9] == 'LINTED', _out(proc)
    proc = _run(SCRIPTS / 'ticket_lint.py', plan, tickets)
    assert proc.returncode == 0 and proc.stdout.strip() == 'PASS', _out(proc)
    proc = _run(SCRIPTS / 'predispatch.py', job, 'WP-01')
    assert proc.returncode == 0 and proc.stdout.startswith('ALLOW'), _out(proc)

    # 4. Real git repo: base commit, builder branch, dispatch at base.
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'impl.py').write_text('VALUE = 1\n', encoding='utf-8')
    base = _commit(repo, 'base')
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    proc = _run(BOARD, 'transition', job, 'WP-01', 'RUNNING',
                '--owner', 'builder-1', cwd=repo)
    assert proc.returncode == 0, _out(proc)
    assert _rows(job)['WP-01'][1] == 'RUNNING'

    # 5. Builder commits the work on the branch; head comes from git.
    (repo / 'impl.py').write_text('VALUE = 2\n', encoding='utf-8')
    head = _commit(repo, 'set VALUE to 2')

    # 6. Builder writes the Return in the documented shape: the Gate block
    #    carries one exit= line plus the Gate command's own output (the
    #    red-green wrapper output is NOT pasted into the Return).
    gate_proc = _run(SCRIPTS / 'gate.py', '--red-green', base, head, '--',
                     GATE_CMD, cwd=repo)
    assert gate_proc.returncode == 0, _out(gate_proc)
    direct = subprocess.run(
        [sys.executable, '-c', 'import impl, sys; sys.exit(0 if impl.VALUE == 2 else 1)'],
        cwd=repo, capture_output=True, text=True, encoding='utf-8',
        errors='replace')
    assert direct.returncode == 0, direct.stderr
    ret = job / 'returns' / 'WP-01.md'
    ret.parent.mkdir(parents=True, exist_ok=True)
    ret.write_text(_return_text(base, head, direct.stdout.strip().splitlines()),
                   encoding='utf-8')
    proc = _run(SCRIPTS / 'return_check.py', ticket, ret, '--repo', repo)
    assert proc.returncode == 0 and proc.stdout.splitlines()[0] == 'ACCEPT', _out(proc)

    # 7. board accept is the ONLY path to DONE (missing on base: no accept
    #    command exists, so this step fails there with the honest reason).
    proc = _run(BOARD, 'accept', job, 'WP-01', cwd=repo)
    assert proc.returncode == 0, (
        'board accept must succeed on head; on base there is no accept command '
        f'(DONE today only via hand-written VERIFIED lines / manual transition, '
        f'bypasses B1/B2): {proc.returncode} {proc.stdout} {proc.stderr}')
    assert _rows(job)['WP-01'][1] == 'DONE', _out(proc)
    evidence = job / 'evidence'
    assert evidence.is_dir() and any(evidence.iterdir()), (
        f'accept must save the gate output under evidence/: {list(evidence.iterdir())
                                                            if evidence.is_dir() else "missing"}')

    # 8. Close check re-verifies and re-runs the Gate: exits 0.
    proc = _run(BOARD, 'reconcile', job, '--close-check', cwd=repo)
    assert proc.returncode == 0, _out(proc)