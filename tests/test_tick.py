"""WP-07: five-minute tick, unattended proof mode, tick-aware stale rule."""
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
import store
from supervision_watch import main

WATCH = ROOT / 'scripts' / 'supervision_watch.py'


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