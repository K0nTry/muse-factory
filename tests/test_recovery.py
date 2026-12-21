"""WP-08: stuck-lane recovery fixtures (ticket C-15)."""
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import store
import supervision_watch as sw

WATCH = ROOT / 'scripts' / 'supervision_watch.py'


def _iso(offset_sec=0):
    return (datetime.now(timezone.utc)
            + timedelta(seconds=offset_sec)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _job(tmp_path, *events):
    job = tmp_path / 'job'
    job.mkdir(exist_ok=True)
    for ev in events:
        store.append(job, ev)
    return job


def _run(*args):
    return subprocess.run([sys.executable, str(WATCH), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=60)


def _quiet(wp='WP-01', ts=None):
    return {'type': 'quiet', 'wp': wp, 'ts': ts or _iso(-400)}


def _dispatched(wp='WP-01', ts=None, model='opencode/qwen3-coder-free',
                provider=None, lane='builder', owner='builder-1'):
    ev = {'type': 'dispatched', 'wp': wp, 'ts': ts or _iso(-600),
          'model': model, 'lane': lane, 'owner': owner}
    if provider:
        ev['provider'] = provider
    return ev


# --- pure recovery plan -------------------------------------------------

def test_recovery_quiet_then_restart_then_second_quiet_duplicate_other_provider():
    now = time.time()
    events = [
        _dispatched(ts=_iso(-1500), model='opencode/qwen3-coder-free'),
        _quiet(ts=_iso(-900)),  # first quiet
    ]
    # after first quiet, no restart yet -> restart
    plan = sw.recovery_plan(events, 'WP-01', now_ts=now)
    assert plan['action'] == 'restart'
    assert plan['wp'] == 'WP-01'

    # Muse records one restart
    events.append({'type': 'restart', 'wp': 'WP-01', 'ts': _iso(-800),
                   'by': 'muse', 'mode': 'restart'})
    plan = sw.recovery_plan(events, 'WP-01', now_ts=now)
    assert plan['action'] == 'wait'

    # second quiet arrives
    events.append(_quiet(ts=_iso(-200)))
    plan = sw.recovery_plan(events, 'WP-01', now_ts=now)
    assert plan['action'] == 'duplicate'
    assert plan['other_provider'] is True
    assert plan['provider'] != 'opencode'  # must move to another provider


def test_recovery_ember_never_duplicated():
    now = time.time()
    events = [
        _dispatched(wp='WP-EM', model='opencode/muse-ember-1.1-free',
                    lane='orchestrator', owner='ember'),
        _quiet(wp='WP-EM', ts=_iso(-900)),
    ]
    plan = sw.recovery_plan(events, 'WP-EM', now_ts=now)
    assert plan['action'] == 'restart'
    assert plan['ember'] is True

    events.append({'type': 'restart', 'wp': 'WP-EM', 'ts': _iso(-800),
                   'by': 'muse', 'mode': 'restart'})
    events.append(_quiet(wp='WP-EM', ts=_iso(-200)))
    plan = sw.recovery_plan(events, 'WP-EM', now_ts=now)
    # Ember is never duplicated: after restart + second quiet, open new Ember thread from STATE
    assert plan['action'] == 'new_thread_same_role'
    assert plan['duplicate'] is False
    assert plan['ember'] is True


def test_recovery_24_minute_bound():
    now = time.time()
    events = [
        _dispatched(ts=_iso(-2000), model='opencode/qwen3-coder-free'),
        _quiet(ts=_iso(-1900)),
        {'type': 'restart', 'wp': 'WP-01', 'ts': _iso(-1800), 'by': 'muse', 'mode': 'restart'},
        _quiet(ts=_iso(-1700)),
        {'type': 'duplicate_opened', 'wp': 'WP-01', 'ts': _iso(-1600),
         'model': 'nvidia/qwen/qwen4-35b-a3b', 'provider': 'nvidia'},
        _quiet(ts=_iso(-1500)),  # duplicate also stuck
    ]
    plan = sw.recovery_plan(events, 'WP-01', now_ts=now)
    assert plan['action'] == 'stop'
    assert plan['failure_card'] is True
    # bound: first quiet at -1900s, now at 0 => 1900s > 24*60? 1900s=31min, so exceeds
    assert plan['exceeded_bound'] is True


def test_recovery_within_24_minute_bound_not_exceeded():
    now = datetime.now(timezone.utc)
    first_quiet = (now - timedelta(minutes=10)).strftime('%Y-%m-%dT%H:%M:%SZ')
    events = [
        _dispatched(ts=(now - timedelta(minutes=20)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                    model='opencode/qwen3-coder-free'),
        {'type': 'quiet', 'wp': 'WP-01', 'ts': first_quiet},
    ]
    plan = sw.recovery_plan(events, 'WP-01', now_ts=now.timestamp())
    assert plan['action'] == 'restart'
    assert plan['exceeded_bound'] is False


# --- CLI recovery mode --------------------------------------------------

def test_tick_recovery_cli_reports_restart(tmp_path):
    job = _job(tmp_path,
               _dispatched(ts=_iso(-1500), model='opencode/qwen3-coder-free'),
               _quiet(ts=_iso(-900)))
    proc = _run('--recover', str(job), '--wp', 'WP-01')
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout.strip()
    assert 'RECOVERY' in out
    assert 'action=restart' in out
    assert 'wp=WP-01' in out


def test_tick_recovery_cli_duplicate_other_provider(tmp_path):
    job = _job(tmp_path,
               _dispatched(ts=_iso(-1500), model='opencode/qwen3-coder-free'),
               _quiet(ts=_iso(-900)),
               {'type': 'restart', 'wp': 'WP-01', 'ts': _iso(-800), 'by': 'muse', 'mode': 'restart'},
               _quiet(ts=_iso(-200)))
    proc = _run('--recover', str(job), '--wp', 'WP-01')
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout.strip()
    assert 'action=duplicate' in out
    assert 'other_provider=true' in out.lower() or 'other_provider=True' in out


def test_recovery_cli_ember_never_duplicated(tmp_path):
    job = _job(tmp_path,
               _dispatched(wp='WP-EM', model='opencode/muse-ember-1.1-free',
                           lane='orchestrator', owner='ember', ts=_iso(-1500)),
               _quiet(wp='WP-EM', ts=_iso(-900)),
               {'type': 'restart', 'wp': 'WP-EM', 'ts': _iso(-800), 'by': 'muse', 'mode': 'restart'},
               _quiet(wp='WP-EM', ts=_iso(-200)))
    proc = _run('--recover', str(job), '--wp', 'WP-EM')
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    assert 'duplicate=false' in out.lower() or 'new_thread_same_role' in out.lower()
    assert 'ember' in out.lower()
