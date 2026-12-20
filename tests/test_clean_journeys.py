"""Clean journeys: owner-confirmed happy path, failure->card->fix, supervision+settle."""
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
IDENTITY = ['-c', 'user.name=test', '-c', 'user.email=' + 'test' + '@' + 'example.invalid']
GOAL_REQUEST = ('Please set impl.VALUE to 2 so the gate passes; a comment-only change '
                'would not count as done.\n')
GOAL_LINES = ['Goal: set impl.VALUE to 2',
              'Done means: the gate command passes on head',
              'Not-count example: a commit that only edits comments']
CHECK_TEXT = 'impl.VALUE == 2'
GATE_CMD = f'"{sys.executable}" -c "import impl; assert impl.VALUE == 2"'


def _run(script, *args, cwd=ROOT, timeout=30):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *map(str, args)],
        cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout)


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


def _repo(tmp_path, name, base_value, head_value, comment=False):
    """Repo with base and head commits: impl.VALUE=base at base, =head at head."""
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'impl.py').write_text(f'VALUE = {base_value}\n', encoding='utf-8')
    base = _commit(repo, 'base')
    head_text = f'VALUE = {head_value}\n' + ('# comment\n' if comment else '')
    (repo / 'impl.py').write_text(head_text, encoding='utf-8')
    head = _commit(repo, 'head')
    return repo, base, head

def _repo_base(tmp_path, name):
    """A repo at its base commit on the builder branch: dispatch happens here,
    the builder's commits come after (head is derived from git at accept)."""
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'impl.py').write_text('VALUE = 1\n', encoding='utf-8')
    base = _commit(repo, 'base')
    _git(repo, 'checkout', '-q', '-b', 'work/wp-01')
    return repo, base


def _plan_text():
    return '\n'.join([
        '# PLAN',
        'Context: temp target, clean journey.',
        'Plan rev: r1',
        'Goal milestone: M1',
        *GOAL_LINES,
        'Design anchors: docs/DESIGN.md#Architecture',
        'Architecture (ARCH): set VALUE to 2 in impl.py.',
        'Non-goals: none',
        'Allowed paths: impl.py',
        'Frozen: none',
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


_RULES_SRC = (ROOT / 'templates' / 'ticket.md').read_text(encoding='utf-8')
_CANONICAL_RULES = _RULES_SRC[_RULES_SRC.index('\nRules:') + 1:].splitlines()


def _ticket_text():
    # The canonical Rules block: predispatch (transition to RUNNING) requires
    # it, and return_check then enforces the builder-lane skills report.
    lines = [
        '# WP-01: set value',
        'Goal: impl.py exposes VALUE 2',
        'Outcome and Checks below are evidence against this Goal; they never replace it.',
        'Milestone: M1',
        'Plan rev: r1',
        'Difficulty: S',
        'Harness: opencode',
        'Lane: builder',
        'Model: opencode/muse-ember-1.1-free',
        'Effort: max',
        'Paid: no',
        'Approval: not-required',
        'Depends on: none',
        'May touch:',
        '- impl.py',
        'Context: set VALUE to 2 in impl.py.',
        'Tasks:',
        '1. set VALUE to 2',
        'Checks:',
        f'- C-01: {CHECK_TEXT}',
        'Gate: ' + GATE_CMD,
        'Gate resource: none',
        'Return: write returns/WP-01.md (do not commit it) and stop.',
    ]
    return '\n'.join(lines + _CANONICAL_RULES) + '\n'


def _write_return(path, base, head, branch, gate_proc):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '# Return WP-01',
        'STATUS: PASS',
        'Attempt: 1 of 2',
        f'Identity: branch={branch} base={base} head={head}',
        'Skills: unlazy=loaded ponytail=lite gsd=core:gsd-fast',
        'Commits:',
        f'- {head} set impl.VALUE to 2',
        f'Gate: {GATE_CMD}',
        'exit=0',
        *gate_proc.stdout.strip().splitlines(),
        'Checks:',
        f'- C-01: PASS {GATE_CMD} exit=0',
        'Files:',
        '- impl.py',
        'UNCHECKED: none',
        'Notes: gate red on base, green on head.',
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _row_status(job, wp):
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if line.startswith(f'| {wp} |'):
            return line.split('|')[2].strip()
    return None


def _direct_gate(repo):
    """Run the Gate command directly (no red-green wrapper): the canonical
    Return Gate block quotes the command's own output, not the wrapper's."""
    return subprocess.run(
        [sys.executable, '-c', 'import impl, sys; sys.exit(0 if impl.VALUE == 2 else 1)'],
        cwd=repo, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=30)

def test_j1_happy_owner_confirmed(tmp_path):
    target = tmp_path / 'target'
    assert _run('init_project.py', 'init-project', target).returncode == 0
    assert _run('init_project.py', 'init-job', target, 'job1').returncode == 0
    job = target / 'runs' / 'job1'

    (job / 'GOAL-REQUEST.md').write_text(GOAL_REQUEST, encoding='utf-8')
    plan = job / 'PLAN.md'
    plan.write_text(_plan_text(), encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{line}\n\nAgreed details.\n' for line in headings
                  if line.startswith('## ')), encoding='utf-8')

    proc = _run('board.py', 'confirm-goal', job)
    assert proc.returncode == 0, _out(proc)
    assert 'GOAL CONFIRMED' in proc.stdout, proc.stdout

    proc = _run('board.py', 'init', '--plan', plan, job)
    assert proc.returncode == 0, _out(proc)
    assert (job / 'BOARD.md').is_file()

    tickets = job / 'tickets'
    ticket = tickets / 'WP-01.md'
    ticket.write_text(_ticket_text(), encoding='utf-8')
    proc = _run('ticket_lint.py', plan, tickets)
    assert proc.returncode == 0, _out(proc)
    assert proc.stdout.strip() == 'PASS', proc.stdout

    repo, base, head = _repo(tmp_path, 'repo', 1, 2)
    proc = _run('gate.py', '--red-green', base, head, '--', GATE_CMD, cwd=repo)
    assert proc.returncode == 0, _out(proc)
    assert 'base exit=1' in proc.stdout and 'head exit=0' in proc.stdout, proc.stdout
    assert 'RED-GREEN: OK' in proc.stdout, proc.stdout

    branch = _git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
    ret = job / 'returns' / 'WP-01.md'
    _write_return(ret, base, head, branch, _direct_gate(repo))
    proc = _run('return_check.py', ticket, ret, '--repo', repo)
    assert proc.returncode == 0, _out(proc)
    assert proc.stdout.splitlines()[0] == 'ACCEPT', proc.stdout


def test_j2_failure_card_fix_evidence(tmp_path):
    job = tmp_path / 'job'
    ticket = job / 'tickets' / 'WP-01.md'
    ticket.parent.mkdir(parents=True)
    ticket.write_text(_ticket_text(), encoding='utf-8')
    repo, base, head = _repo(tmp_path, 'repo', 1, 1, comment=True)

    gate_proc = _run('gate.py', '--red-green', base, head, '--', GATE_CMD, cwd=repo)
    assert gate_proc.returncode == 1, _out(gate_proc)
    assert 'RED-GREEN: NOT GREEN ON HEAD' in gate_proc.stdout, gate_proc.stdout

    failed = ' | '.join(gate_proc.stdout.strip().splitlines())
    card = _run('failure_card.py',
                '--title', 'GATE RED',
                '--failed', failed,
                '--now', 'Fix impl.VALUE to 2 and rerun the gate',
                '--help', 'See core/flow.md')
    assert card.returncode == 0, _out(card)
    for heading in ('## 1. What failed', '## 2. What you do now',
                    '## 3. Copy this if you want help'):
        assert heading in card.stdout, card.stdout
    assert 'NOT GREEN ON HEAD' in card.stdout, card.stdout

    (repo / 'impl.py').write_text('VALUE = 2\n', encoding='utf-8')
    fixed = _commit(repo, 'fix value')
    gate_proc = _run('gate.py', '--red-green', base, fixed, '--', GATE_CMD, cwd=repo)
    assert gate_proc.returncode == 0, _out(gate_proc)
    assert 'RED-GREEN: OK' in gate_proc.stdout, gate_proc.stdout

    branch = _git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
    ret = job / 'returns' / 'WP-01.md'
    _write_return(ret, base, fixed, branch, _direct_gate(repo))
    proc = _run('return_check.py', ticket, ret, '--repo', repo)
    assert proc.returncode == 0, _out(proc)
    assert proc.stdout.splitlines()[0] == 'ACCEPT', proc.stdout

    ev = _run('evidence_card.py', ret)
    assert ev.returncode == 0, _out(ev)
    assert 'Verdict: PASS' in ev.stdout, ev.stdout
    low = ev.stdout.lower()
    assert 'c:\\users' not in low and 'c:/users' not in low, ev.stdout


def test_j3_supervision_and_settle(tmp_path):
    job = tmp_path / 'job'
    job.mkdir()
    state = job / 'STATE.md'
    state.write_text(
        '# STATE\n'
        'Job: job\n'
        'Updated: 2000-01-01T00:00:00Z\n'
        'Goal: ship clean journey\n'
        'Phase: build WP-01\n'
        'Decisions: none\n'
        'VERIFIED: none\n'
        'NOT VERIFIED: all\n'
        'Attempts: WP-01: 1 of 2\n'
        'Paid calls used: none\n'
        'Stop reason: none\n'
        'Next: run the gate\n'
        'Result: waiting on question\n', encoding='utf-8')
    old = 946684800.0  # 2000-01-01T00:00:00Z
    os.utime(state, (old, old))

    db = tmp_path / 'opencode.db'
    now = int(time.time() * 1000)
    conn = sqlite3.connect(db)
    conn.executescript(
        'CREATE TABLE session_v2(id TEXT, title TEXT, time_created INTEGER,'
        ' time_updated INTEGER, time_idle INTEGER, idle_outcome TEXT, directory TEXT);'
        'CREATE TABLE session_part(session_id TEXT, type TEXT, ordinal INTEGER,'
        ' data TEXT, time_created INTEGER);')
    conn.executemany('INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?)', [
        ('ses_pending', 'Pending title', now - 900_000, now - 1_000, None, None,
         str(job.resolve())),
        ('ses_done', 'Done title', now - 800_000, now - 2_000, now - 2_000, 'succeeded',
         str(job.resolve())),
    ])
    conn.execute('INSERT INTO session_part VALUES (?,?,?,?,?)', (
        'ses_pending', 'tool', 0,
        json.dumps({'type': 'tool', 'name': 'question', 'state': {'status': 'running'}}),
        now - 1_000))
    conn.commit()
    conn.close()

    watch = _run('supervision_watch.py', '--db', db, '--once', '--limit', '10')
    assert watch.returncode == 0, _out(watch)
    lines = watch.stdout.splitlines()
    assert any(l.startswith('EVENT PENDING-QUESTION ses_pending ') for l in lines), watch.stdout
    assert any(l.startswith('EVENT FINISH ses_done ') for l in lines), watch.stdout

    settle = _run('daily_state.py', 'settle', job, '--db', db, '--date', '2026-12-15')
    assert settle.returncode == 0, _out(settle)
    assert 'HANDOFF previous-thread=ses_pending' in settle.stdout, settle.stdout
    daily = job / 'daily' / '2026-12-15.md'
    assert 'Previous thread: ses_pending' in daily.read_text(encoding='utf-8')

    hb = _run('heartbeat.py', state, '30')
    assert hb.stdout.strip() == 'STALE', _out(hb)
    assert hb.returncode == 1, _out(hb)
