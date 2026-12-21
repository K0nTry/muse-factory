"""Supervisor attempt exception: one recorded extra attempt (attempt 3) per WP.

Events log only; cost_policy.yaml and DEFAULTS stay at max_attempts 2.
"""
import subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import predispatch
import store
from test_predispatch import _board, _ticket

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'


def _job(tmp_path, wp='WP-001', dispatched=2):
    job = tmp_path / 'job'
    _ticket(job, wp)
    _board(job, [(wp, 'TODO', 0)])
    for i in range(dispatched):
        store.append(job, {'type': 'dispatched', 'wp': wp, 'n': i})
    return job


def _exception(job, wp='WP-001'):
    store.append(job, {'type': 'attempt_exception', 'wp': wp, 'by': 'muse',
                       'words': 'one more try', 'ts': '2026-01-01T00:00:00Z'})


def _cap_reasons(job, wp='WP-001'):
    _d, reasons, _f = predispatch.check(job, wp, guard_fn=lambda: 0)
    return [r for r in reasons if r.startswith('attempt cap reached')]


def _cli(job, *args):
    return subprocess.run([sys.executable, str(BOARD), 'attempt-exception',
                           str(job), *args],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')


def test_no_exception_blocks_at_cap_two(tmp_path):
    job = _job(tmp_path)
    assert _cap_reasons(job) == ['attempt cap reached (2/2)']


def test_exception_allows_third_and_blocks_fourth(tmp_path):
    job = _job(tmp_path)
    _exception(job)
    assert _cap_reasons(job) == []
    store.append(job, {'type': 'dispatched', 'wp': 'WP-001', 'n': 2})
    assert _cap_reasons(job) == ['attempt cap reached (3/3)']


def test_exception_for_other_wp_does_not_help(tmp_path):
    job = _job(tmp_path)
    _exception(job, wp='WP-002')
    assert _cap_reasons(job) == ['attempt cap reached (2/2)']


def test_cli_records_exception(tmp_path):
    job = _job(tmp_path)
    proc = _cli(job, 'WP-001', '--words', 'owner ok')
    assert proc.returncode == 0, proc.stderr
    assert 'ATTEMPT-EXCEPTION WP-001 by=muse' in proc.stdout
    ev = [e for e in store.read_events(job) if e['type'] == 'attempt_exception']
    assert len(ev) == 1 and ev[0]['wp'] == 'WP-001' and ev[0]['words'] == 'owner ok'


def test_cli_refuses_empty_words(tmp_path):
    job = _job(tmp_path)
    assert _cli(job, 'WP-001', '--words', '  ').returncode == 2
    assert _cli(job, 'WP-001').returncode == 2


def test_cli_refuses_before_cap_reached(tmp_path):
    job = _job(tmp_path, dispatched=1)
    assert _cli(job, 'WP-001', '--words', 'early').returncode == 2


def test_cli_refuses_second_exception(tmp_path):
    job = _job(tmp_path)
    assert _cli(job, 'WP-001', '--words', 'first').returncode == 0
    assert _cli(job, 'WP-001', '--words', 'second').returncode == 2


def test_policy_still_two():
    assert predispatch.DEFAULTS['max_attempts'] == 2
    assert predispatch.load_policy()['max_attempts'] == 2
    assert 'max_attempts: 2' in (ROOT / 'cost_policy.yaml').read_text(encoding='utf-8')


# ------------------------------------------------- board transition RUNNING
import test_bypass_p2 as p2


def _cycle(job, repo, *statuses):
    for status in statuses:
        proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', status, cwd=repo)
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_transition_third_refused_without_exception(tmp_path):
    job, repo = p2._job(tmp_path), p2._repo(tmp_path)
    _cycle(job, repo, 'RUNNING', 'TODO', 'RUNNING', 'TODO')
    proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=repo)
    assert proc.returncode == 1
    assert 'dispatch cap reached for WP-01 (2/2)' in proc.stderr
    assert 'reissue requires F9/F15' in proc.stderr


def test_transition_third_accepted_with_exception_fourth_refused(tmp_path):
    job, repo = p2._job(tmp_path), p2._repo(tmp_path)
    _cycle(job, repo, 'RUNNING', 'TODO', 'RUNNING', 'TODO')
    store.append(job, {'type': 'attempt_exception', 'wp': 'WP-01', 'by': 'muse',
                       'words': 'one more try', 'ts': '2026-01-01T00:00:00Z'})
    _cycle(job, repo, 'RUNNING')  # third: no F9/F15 note needed
    events = store.read_events(job)
    dispatched = [e for e in events if e['type'] == 'dispatched']
    assert [e['attempt'] for e in dispatched] == [1, 2, 3]
    assert not [e for e in events if e['type'] == 'reissue']
    _cycle(job, repo, 'TODO')
    proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=repo)
    assert proc.returncode == 1
    assert 'dispatch cap reached for WP-01 (3/3)' in proc.stderr
