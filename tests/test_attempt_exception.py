"""Attempt-exception/reissue removed: escalation + Muse decision replace them.

Board CLI `attempt-exception` is gone; a third dispatch is refused by the
board cap (no F9/F15 reissue path); historic `attempt_exception` events stay
readable and count as an open escalation at close-check.
"""
import subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import store
import test_bypass_p2 as p2

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'


def _cycle(job, repo, *statuses):
    for status in statuses:
        proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', status, cwd=repo)
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_attempt_exception_cli_removed(tmp_path):
    job, repo = p2._job(tmp_path), p2._repo(tmp_path)
    proc = subprocess.run([sys.executable, str(BOARD), 'attempt-exception',
                           str(job), 'WP-01', '--words', 'x'],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=str(repo))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'invalid choice' in proc.stderr


def test_transition_third_refused_no_reissue_wording(tmp_path):
    job, repo = p2._job(tmp_path), p2._repo(tmp_path)
    _cycle(job, repo, 'RUNNING', 'TODO', 'RUNNING', 'TODO')
    proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'dispatch cap reached for WP-01 (2/2)' in proc.stderr
    assert 'reissue' not in proc.stderr.lower()
    assert 'muse-decision' in proc.stderr


def test_historic_attempt_exception_records_no_new_events(tmp_path):
    job, repo = p2._job(tmp_path), p2._repo(tmp_path)
    _cycle(job, repo, 'RUNNING', 'TODO', 'RUNNING', 'TODO')
    store.append(job, {'type': 'attempt_exception', 'wp': 'WP-01', 'by': 'muse',
                       'words': 'one more try', 'ts': '2026-01-01T00:00:00Z'})
    proc = p2._run(p2.BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr  # board cap ignores it
    events = store.read_events(job)
    assert not [e for e in events if e['type'] == 'reissue']
