"""Board escalation + self-confirmation gates (close-gaps lane A).

Second failure on a package -> `escalated` event + BLOCKED; only a recorded
Muse decision unblocks. A confirm-goal record claiming Muse confirmed but
made by orchestrator/builder is rejected.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import store
from test_board import _confirm_goal, _init, _rows, _run, _strip_goal_confirmation, _ticket

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'


def _job(tmp_path, wp='WP-001'):
    job = tmp_path / 'job'
    _ticket(job, wp)
    _init(job)
    return job


def _go(job, *args):
    proc = _run(*args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def _status(job, wp='WP-001'):
    _run('reconcile', job)
    return _rows(job)[wp][1]


def _events(job, etype, wp='WP-001'):
    return [e for e in store.read_events(job)
            if e.get('type') == etype and e.get('wp') == wp]


def _two_failures(job):
    _go(job, 'transition', job, 'WP-001', 'RUNNING')
    _go(job, 'transition', job, 'WP-001', 'BLOCKED', '--note', 'F1 first failure')
    _go(job, 'transition', job, 'WP-001', 'TODO')
    _go(job, 'transition', job, 'WP-001', 'RUNNING')
    _go(job, 'transition', job, 'WP-001', 'BLOCKED', '--note', 'F2 second failure')


def test_second_failure_escalates_and_blocks(tmp_path):
    job = _job(tmp_path)
    _two_failures(job)
    assert len(_events(job, 'escalated')) == 1
    assert _status(job) == 'BLOCKED'


def test_first_failure_does_not_escalate(tmp_path):
    job = _job(tmp_path)
    _go(job, 'transition', job, 'WP-001', 'RUNNING')
    _go(job, 'transition', job, 'WP-001', 'BLOCKED', '--note', 'F1 first failure')
    assert _events(job, 'escalated') == []
    _go(job, 'transition', job, 'WP-001', 'TODO')  # ordinary retry still flows


def test_escalated_unblock_needs_muse_decision(tmp_path):
    job = _job(tmp_path)
    _two_failures(job)
    proc = _run('transition', job, 'WP-001', 'TODO')
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'muse' in proc.stderr.lower()
    _go(job, 'muse-decision', job, 'WP-001', '--decision', 'retry')
    assert _status(job) == 'TODO'
    # Board cap now allows a third attempt; predispatch.py still caps at 2
    # (cross-lane, reconciled at merge) — board must not refuse with its own cap.
    proc = _run('transition', job, 'WP-001', 'RUNNING')
    assert 'dispatch cap reached' not in proc.stderr


def test_muse_decision_must_be_by_muse(tmp_path):
    job = _job(tmp_path)
    _two_failures(job)
    proc = _run('muse-decision', job, 'WP-001', '--decision', 'retry',
                '--by', 'orchestrator')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert _status(job) == 'BLOCKED'


def test_close_check_refuses_open_escalation(tmp_path):
    job = _job(tmp_path)
    _two_failures(job)
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'escalat' in proc.stdout.lower()


def test_confirm_goal_by_orchestrator_refused(tmp_path):
    job = _job(tmp_path)
    _strip_goal_confirmation(job)
    for bad in ('orchestrator', 'builder', 'recorded-by-orchestrator'):
        proc = _run('confirm-goal', job, '--by', bad)
        assert proc.returncode == 2, (bad, proc.stdout, proc.stderr)
        assert 'GOAL GATE:' in proc.stderr
    state = (job / 'STATE.md').read_text(encoding='utf-8')
    assert 'Goal confirmed hash:' not in state
    _confirm_goal(job)  # muse still works


def test_self_confirmed_state_rejected_at_plan_and_close_check(tmp_path):
    job = _job(tmp_path)
    state = job / 'STATE.md'
    text = state.read_text(encoding='utf-8').replace(
        'Goal confirmed by: muse', 'Goal confirmed by: orchestrator')
    text = text.replace('declared by muse', 'declared by orchestrator')
    state.write_text(text, encoding='utf-8')
    proc = _run('plan', job, '--slots', '1')
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'confirm' in proc.stderr.lower()
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'confirm' in proc.stdout.lower()


def test_historic_attempt_exception_is_open_escalation_not_crash(tmp_path):
    job = _job(tmp_path)
    store.append(job, {'type': 'dispatched', 'wp': 'WP-001', 'n': 1, 'ts': '2026-01-01T00:00:00Z'})
    store.append(job, {'type': 'dispatched', 'wp': 'WP-001', 'n': 2, 'ts': '2026-01-01T00:00:00Z'})
    store.append(job, {'type': 'attempt_exception', 'wp': 'WP-001', 'by': 'muse',
                       'words': 'one more try', 'ts': '2026-01-01T00:00:00Z'})
    proc = _run('reconcile', job, '--close-check')
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'escalat' in proc.stdout.lower()
    proc = _run('transition', job, 'WP-001', 'TODO')
    assert proc.returncode != 0, proc.stdout + proc.stderr  # not silently unblocked
