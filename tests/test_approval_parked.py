"""Approval-parked lane: interrupt at first sight, never restart, duplicate on a runtime that cannot ask."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import store
import supervision_watch
from supervision_watch import main

WATCH = ROOT / 'scripts' / 'supervision_watch.py'


def _iso(offset_sec=0):
    return (datetime.now(timezone.utc)
            + timedelta(seconds=offset_sec)).strftime('%Y-%m-%dT%H:%M:%SZ')


# --- classification ---------------------------------------------------------

@pytest.mark.parametrize(('event', 'expected'), [
    ({'status': 'waiting', 'pending_approval': True}, 'APPROVAL_PARKED'),
    ({'status': 'running', 'pending_approval': {'tool': 'write'}}, 'APPROVAL_PARKED'),
    # wins over QUESTION / UNCLEAR / NONE
    ({'status': 'waiting', 'pending_approval': True, 'pending_count': 2}, 'APPROVAL_PARKED'),
    ({'status': 'question', 'pending_approval': True}, 'APPROVAL_PARKED'),
    ({'status': 'running', 'pending_approval': True, 'text': 'error while waiting'}, 'APPROVAL_PARKED'),
    # unchanged without the key / with an empty value
    ({'status': 'running'}, 'NONE'),
    ({'status': 'waiting'}, 'UNCLEAR'),
    ({'status': 'running', 'pending_approval': False}, 'NONE'),
    ({'status': 'running', 'pending_approval': {}}, 'NONE'),
    ({'pending_count': 1, 'status': 'waiting'}, 'QUESTION'),
])
def test_classify_approval_parked(event, expected, tmp_path, capsys):
    path = tmp_path / 'event.json'
    path.write_text(json.dumps(event), encoding='utf-8')
    assert main(['--classify', str(path)]) == 0
    assert capsys.readouterr().out == f'{expected}\n'


# --- pure plan --------------------------------------------------------------

def test_bound_is_60_seconds():
    assert supervision_watch.APPROVAL_PARK_BOUND_SEC == 60


def test_first_sight_interrupts():
    plan = supervision_watch.approval_park_plan(1000, 1000)
    assert plan['action'] == 'interrupt'
    assert plan['restart_allowed'] is False
    assert plan['exceeded_bound'] is False
    plan = supervision_watch.approval_park_plan(1000, 1060)
    assert plan['action'] == 'interrupt' and plan['exceeded_bound'] is False


def test_over_bound_still_interrupts_and_flags():
    plan = supervision_watch.approval_park_plan(1000, 1061)
    assert plan['action'] == 'interrupt'
    assert plan['exceeded_bound'] is True
    assert plan['restart_allowed'] is False


@pytest.mark.parametrize('restarts', [1, 2, 5])
def test_never_restart(restarts):
    plan = supervision_watch.approval_park_plan(1000, 1010, restarts=restarts)
    assert plan['action'] in ('interrupt', 'duplicate')
    assert plan['action'] != 'restart'
    assert plan['restart_allowed'] is False


def test_after_interrupt_duplicate_on_runtime_that_cannot_ask():
    plan = supervision_watch.approval_park_plan(1000, 1010, interrupted=True)
    assert plan['action'] == 'duplicate'
    assert plan['runtime'] == 'auto-accept-edits'
    assert 'approval' not in plan['runtime']
    assert plan['restart_allowed'] is False
    assert plan['failure_card'] is False


def test_duplicate_also_parks_stops_with_failure_card():
    plan = supervision_watch.approval_park_plan(1000, 1010, interrupted=True, duplicate_parked=True)
    assert plan['action'] == 'stop'
    assert plan['failure_card'] is True
    assert plan['restart_allowed'] is False
    plan = supervision_watch.approval_park_plan(1000, 1010, duplicate_parked=True)
    assert plan['action'] == 'stop' and plan['failure_card'] is True


# --- tick integration -------------------------------------------------------

def _job(tmp_path, *events):
    job = tmp_path / 'job'
    job.mkdir(exist_ok=True)
    for ev in events:
        store.append(job, ev)
    return job


def _tick(job, tmp_path):
    return subprocess.run(
        [sys.executable, str(WATCH), '--tick', str(job), '--db', str(tmp_path / 'absent.db')],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)


def test_tick_interrupts_parked_lane_at_once(tmp_path):
    # fresh activity: no quiet episode can be pending, yet the parked lane is planned at once
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-02', 'ts': _iso(-5), 'thread_id': 'thr-2'},
               {'type': 'approval_parked', 'wp': 'WP-02', 'ts': _iso(-2)})
    proc = _tick(job, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert 'wp=WP-02 action=interrupt' in proc.stdout
    assert 'action=restart' not in proc.stdout and 'ready=restart' not in proc.stdout
    assert proc.stdout.strip().splitlines()[-1].startswith('TICK ok lanes=1')


def test_tick_never_restarts_parked_lane_even_when_quiet(tmp_path):
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-02', 'ts': _iso(-4000)},
               {'type': 'approval_parked', 'wp': 'WP-02', 'ts': _iso(-3900)})
    proc = _tick(job, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert 'wp=WP-02 action=interrupt' in proc.stdout
    assert 'action=restart' not in proc.stdout
    assert 'ready=restart' not in proc.stdout


def test_tick_after_interrupt_plans_duplicate(tmp_path):
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-02', 'ts': _iso(-30)},
               {'type': 'approval_parked', 'wp': 'WP-02', 'ts': _iso(-20)},
               {'type': 'interrupted', 'wp': 'WP-02', 'ts': _iso(-10)})
    proc = _tick(job, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert 'wp=WP-02 action=duplicate runtime=auto-accept-edits' in proc.stdout


def test_tick_duplicate_parked_stops(tmp_path):
    job = _job(tmp_path,
               {'type': 'dispatched', 'wp': 'WP-02', 'ts': _iso(-50)},
               {'type': 'approval_parked', 'wp': 'WP-02', 'ts': _iso(-40)},
               {'type': 'interrupted', 'wp': 'WP-02', 'ts': _iso(-30)},
               {'type': 'duplicate_opened', 'wp': 'WP-02', 'ts': _iso(-20)},
               {'type': 'approval_parked', 'wp': 'WP-02', 'ts': _iso(-10)})
    proc = _tick(job, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert 'wp=WP-02 action=stop' in proc.stdout
    assert 'failure_card=1' in proc.stdout


def test_tick_without_parked_event_unchanged(tmp_path):
    job = _job(tmp_path, {'type': 'dispatched', 'wp': 'WP-01', 'ts': _iso(-10)})
    proc = _tick(job, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == 'TICK ok lanes=1 quiet=0 cooling=0 pi=unobserved'


# --- readback: a non allow/deny permission is already a MISMATCH ------------

def test_readback_approval_required_is_mismatch(tmp_path, capsys):
    ticket = tmp_path / 'ticket.md'
    ticket.write_text('Harness: codex\nModel: gpt-6.2-sol\nEffort: medium\nPermission: full-access\n',
                      encoding='utf-8')
    evidence = tmp_path / 'evidence.json'
    evidence.write_text(json.dumps({
        'threadId': 't3-fixture', 'providerInstanceId': 'p', 'model': 'gpt-6.2-sol',
        'driverKind': 'codex', 'reasoningEffort': 'medium', 'runtimeMode': 'approval-required'}),
        encoding='utf-8')
    rc = main(['--readback', '--ticket', str(ticket), '--t3-evidence', str(evidence),
               '--thread', 't3-fixture', '--enforce'])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out.startswith('LANE_READBACK MISMATCH')
    assert 'fields=permission' in captured.err
