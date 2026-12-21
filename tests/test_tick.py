"""WP-07: five-minute tick, unattended proof mode, tick-aware stale rule."""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import board
import store
from supervision_watch import main

WATCH = ROOT / 'scripts' / 'supervision_watch.py'
PROOF = ROOT / 'scripts' / 'proof_check.py'
KIT_PROOF = ROOT / 'cold-owner-kit' / 'proof_check.py'


def _iso(offset_sec=0):
    return (datetime.now(timezone.utc)
            + timedelta(seconds=offset_sec)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=60)


def _job(tmp_path, *events):
    job = tmp_path / 'job'
    job.mkdir(exist_ok=True)
    for ev in events:
        store.append(job, ev)
    return job


def _tick(job, *extra):
    return _run(WATCH, '--tick', job, *extra)


def _fixture_db(tmp_path, sessions):
    """sessions: (id, title, updated_age_sec); no idle outcome, so classify
    yields RUNNING when fresh inside the window, STALL when older."""
    now = int(time.time() * 1000)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.executescript(
        'CREATE TABLE session_v2(id TEXT, title TEXT, time_created INTEGER,'
        ' time_updated INTEGER, time_idle INTEGER, idle_outcome TEXT);'
        'CREATE TABLE session_part(session_id TEXT, type TEXT, ordinal INTEGER,'
        ' data TEXT, time_created INTEGER);')
    conn.executemany('INSERT INTO session_v2 VALUES (?,?,?,?,?,?)',
                     [(sid, title, now - age * 1000 - 60_000, now - age * 1000,
                       None, None) for sid, title, age in sessions])
    conn.commit()
    conn.close()
    return db


# --- Task 1: supervision_watch --tick --------------------------------------

def test_tick_clean_shape_exit0(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == 'TICK ok lanes=1 quiet=0 cooling=0 pi=unobserved'


def test_tick_quiet_after_300s_silence(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'TICK ok lanes=1 quiet=1 cooling=0' in proc.stdout
    quiet = [ev for ev in store.read_events(job) if ev.get('type') == 'quiet']
    assert len(quiet) == 1 and quiet[0]['wp'] == 'WP-01'
    # second tick, same quiet episode: no second event
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'quiet=0' in proc.stdout
    quiet = [ev for ev in store.read_events(job) if ev.get('type') == 'quiet']
    assert len(quiet) == 1


def test_tick_new_activity_resets_the_episode(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    assert 'quiet=1' in _tick(job, '--db', str(tmp_path / 'absent.db')).stdout
    store.append(job, {'type': 'transition', 'wp': 'WP-01', 'status': 'VERIFY',
                       'ts': _iso(-1)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'quiet=0' in proc.stdout  # activity 1s ago: not silent
    # silence again: a fresh quiet event is allowed (new episode)
    old = tmp_path / 'job2'
    old.mkdir()
    store.append(old, {'type': 'dispatched', 'wp': 'WP-02', 'ts': _iso(-400)})
    proc = _tick(old, '--db', str(tmp_path / 'absent.db'))
    assert 'quiet=1' in proc.stdout


def test_tick_no_open_round_no_quiet(tmp_path):
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)},
               {'type': 'accepted', 'wp': 'WP-01', 'ts': _iso(-350)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'TICK ok lanes=0 quiet=0' in proc.stdout


def test_tick_fresh_db_session_suppresses_quiet(tmp_path):
    db = _fixture_db(tmp_path, [('ses_run', 'Run', 1)])
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    proc = _tick(job, '--db', str(db))
    assert proc.returncode == 0, proc.stderr
    assert 'quiet=0' in proc.stdout  # a live OpenCode session: the lane works


def test_tick_stale_db_session_does_not_suppress(tmp_path):
    db = _fixture_db(tmp_path, [('ses_stall', 'Stall', 400)])
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    proc = _tick(job, '--db', str(db))
    assert proc.returncode == 0, proc.stderr
    assert 'quiet=1' in proc.stdout  # STALL is not activity


def test_tick_missing_db_warns_and_judges_on_events(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'warning' in proc.stderr
    assert 'quiet=1' in proc.stdout


def test_tick_pi_compares_recorded_t3_between_ticks(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)})
    first = tmp_path / 't3_a.txt'
    first.write_text('thread A state 1\n', encoding='utf-8')
    second = tmp_path / 't3_b.txt'
    second.write_text('thread A state 2\n', encoding='utf-8')
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'), '--t3-file', first)
    assert proc.returncode == 0, proc.stderr
    assert 'pi=unobserved' in proc.stdout  # first observation: no previous
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'), '--t3-file', first)
    assert 'pi=unchanged' in proc.stdout
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'), '--t3-file', second)
    assert proc.returncode == 0, proc.stderr
    assert 'pi=changed' in proc.stdout
    assert (job / 't3_last.txt').read_text(encoding='utf-8').strip() == 'thread A state 2'


def test_tick_missing_t3_file_exit2(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'),
                 '--t3-file', tmp_path / 'nope.txt')
    assert proc.returncode == 2
    assert 'TICK ERROR' in proc.stderr


def test_tick_corrupt_events_exit2(tmp_path):
    job = tmp_path / 'job'
    job.mkdir()
    (job / 'events.jsonl').write_text('not json\n', encoding='utf-8')
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 2
    assert 'TICK ERROR' in proc.stderr


def test_tick_missing_jobdir_exit2(tmp_path):
    proc = _tick(tmp_path / 'absent', '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 2
    assert 'job dir missing' in proc.stderr


def test_tick_writes_state_for_the_board_rule(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    state = json.loads((job / 'tick.state').read_text(encoding='utf-8'))
    assert state['lanes'] == 1 and state['quiet'] == 0
    assert state['ts']


def test_tick_cooling_counts_usage_hits(tmp_path):
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)},
               {'type': 'usage_hit', 'wp': 'WP-02', 'model': 'x', 'ts': _iso(-20)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'))
    assert proc.returncode == 0, proc.stderr
    assert 'cooling=1' in proc.stdout


def test_tick_quiet_sec_override_declared_long_command(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-400)})
    proc = _tick(job, '--db', str(tmp_path / 'absent.db'), '--quiet-sec', '900')
    assert proc.returncode == 0, proc.stderr
    assert 'quiet=0' in proc.stdout  # 400s < 900s window: not quiet yet


def test_tick_rejects_combinations(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(['--tick', str(tmp_path), '--once'])
    with pytest.raises(SystemExit):
        main(['--tick', str(tmp_path), '--state-file', str(tmp_path / 's.json')])


# --- Task 2: proof_check unattended mode ------------------------------------

FAULT_HEADER = 'id,fault,detected,fixed'


def _faults_csv(path, count=9, unresolved=0):
    rows = []
    for index in range(count):
        detected = 'no' if index < unresolved else 'yes'
        rows.append([str(index + 1), f'fault-{index + 1}', detected,
                     'yes' if detected == 'yes' else 'no'])
    with open(path, 'w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(FAULT_HEADER.split(','))
        writer.writerows(rows)


def _unattended_job(tmp_path, events=(), faults=None):
    job = tmp_path / 'job'
    (job / 'evidence').mkdir(parents=True)
    for ev in events:
        store.append(job, ev)
    if faults is not None:
        _faults_csv(job / 'evidence' / 'faults.csv', count=faults)
    return job


def test_unattended_clean_pass(tmp_path):
    job = _unattended_job(
        tmp_path,
        events=[{'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-100)},
                {'type': 'accepted', 'wp': 'WP-01', 'ts': _iso(-50)}],
        faults=9)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == 'VERDICT PASS owner_messages=0 owner_clicks=0 faults=9/9'


def test_unattended_owner_message_fail(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'owner_message', 'ts': _iso(-80)}],
                          faults=9)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert ('VERDICT FAIL owner_messages=1 owner_clicks=0 faults=9/9'
            in proc.stdout)


def test_unattended_owner_click_fail(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'owner_click', 'ts': _iso(-80)}],
                          faults=9)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert ('VERDICT FAIL owner_messages=0 owner_clicks=1 faults=9/9'
            in proc.stdout)


def test_unattended_unresolved_fault_fail(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-90)}],
                          faults=9)
    _faults_csv(job / 'evidence' / 'faults.csv', count=9, unresolved=1)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert 'VERDICT FAIL' in proc.stdout and 'faults=8/9' in proc.stdout


def test_unattended_missing_faults_incomplete(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-90)}])
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')
    assert 'VERDICT PASS' not in proc.stdout


def test_unattended_short_faults_incomplete(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-90)}],
                          faults=8)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')


def test_unattended_missing_events_incomplete(tmp_path):
    job = tmp_path / 'job'
    (job / 'evidence').mkdir(parents=True)
    _faults_csv(job / 'evidence' / 'faults.csv', count=9)
    proc = _run(PROOF, 'unattended', job)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')


def test_unattended_missing_jobdir_exit2(tmp_path):
    proc = _run(PROOF, 'unattended', tmp_path / 'absent')
    assert proc.returncode == 2
    assert proc.stdout.strip() == f'VERDICT MISSING {tmp_path / "absent"}'


def test_unattended_expect_override(tmp_path):
    job = _unattended_job(tmp_path,
                          events=[{'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-90)}],
                          faults=10)
    proc = _run(PROOF, 'unattended', job, '--expect', 10)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == 'VERDICT PASS owner_messages=0 owner_clicks=0 faults=10/10'


def test_cold_owner_kit_copy_identical():
    first = hashlib.sha256(PROOF.read_bytes()).hexdigest()
    second = hashlib.sha256(KIT_PROOF.read_bytes()).hexdigest()
    assert first == second


# --- Task 3: board.py tick-aware stale rule ---------------------------------

ROWS_RUNNING = [{'status': 'RUNNING'}]


def _stale_job(tmp_path, state_age_min=None, tick_age_min=None):
    job = tmp_path / 'job'
    job.mkdir(exist_ok=True)
    if state_age_min is not None:
        (job / 'STATE.md').write_text(
            f'# STATE\nUpdated: {_iso(-int(state_age_min * 60))}\n', encoding='utf-8')
    if tick_age_min is not None:
        (job / 'tick.state').write_text(
            json.dumps({'ts': _iso(-int(tick_age_min * 60))}), encoding='utf-8')
    return job


def test_stale_rule_frees_only_when_tick_also_stale(tmp_path):
    job = _stale_job(tmp_path, state_age_min=45)
    assert board._supervision_lost_line(job, ROWS_RUNNING) is not None
    job2 = _stale_job(tmp_path, state_age_min=45, tick_age_min=1)
    assert board._supervision_lost_line(job2, ROWS_RUNNING) is None  # live tick: kept
    job3 = _stale_job(tmp_path, state_age_min=45, tick_age_min=45)
    assert board._supervision_lost_line(job3, ROWS_RUNNING) is not None


def test_stale_rule_fresh_state_never_lost(tmp_path):
    job = _stale_job(tmp_path, state_age_min=1, tick_age_min=99)
    assert board._supervision_lost_line(job, ROWS_RUNNING) is None


def test_stale_rule_missing_state_still_needs_stale_tick(tmp_path):
    job = _stale_job(tmp_path)
    lost = board._supervision_lost_line(job, ROWS_RUNNING)
    assert lost is not None and 'STATE missing' in lost
    job2 = _stale_job(tmp_path, tick_age_min=1)
    assert board._supervision_lost_line(job2, ROWS_RUNNING) is None


def test_stale_rule_corrupt_tick_state_falls_back_to_mtime(tmp_path):
    job = _stale_job(tmp_path, state_age_min=45)
    (job / 'tick.state').write_text('{broken', encoding='utf-8')  # mtime now: fresh
    assert board._supervision_lost_line(job, ROWS_RUNNING) is None


def test_stale_rule_parallel_lanes_stay_legal(tmp_path):
    job = _stale_job(tmp_path, state_age_min=45, tick_age_min=1)
    rows = [{'status': 'RUNNING'}, {'status': 'RUNNING'}]
    assert board._supervision_lost_line(job, rows) is None