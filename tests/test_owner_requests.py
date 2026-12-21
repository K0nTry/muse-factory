"""WP-04: numbered owner requests (R<n>) and lock-aware confirm-goal.

C-10: an INTENT R-number the PLAN does not cover refuses confirm-goal with
'GOAL GATE: R<n> uncovered' and exit 2 (the first uncovered is named).
C-11: full coverage prints GOAL CONFIRMED goal=... plan=... and exit 0; this
suite passing is the ticket gate.
Backward compat: an INTENT without R-numbered requests confirms as before,
including a STATE that only records goal=/plan= hashes (legacy jobs such as
runs/factory-final today).
Locks: confirm-goal binds the core/locks.md hash into STATE; a later change
refuses the goal gate without owner words and proceeds with them.
"""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
sys.path.insert(0, str(ROOT / 'scripts'))
import board as board_mod  # noqa: E402  (in-process goal_gate_error checks)

_GOAL_LINES = ['Goal: ship the thing',
               'Done means: the thing works and the tests pass',
               'Not-count example: code merged without passing tests']
_SECTIONS = ('Owner words', 'Goal', 'Bar', 'Must not change', 'Speed and cost',
             'Proof of done', 'Gates')
_LOCKS_ENV = 'FACTORY_LOCKS_PATH'


def _run(*args, env=None):
    return subprocess.run([sys.executable, str(BOARD), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', env=env)


def _job(tmp_path, requests=(), covers=None, approval=False):
    """A confirmable job; requests = R-numbers in INTENT, covers = PLAN line."""
    job = tmp_path / 'job'
    job.mkdir(parents=True, exist_ok=True)
    words = 'Please ship the thing: it works end to end.\n'
    if approval:
        words += 'Lock change approved: ship it, the lock note is fine.\n'
    (job / 'GOAL-REQUEST.md').write_text(words, encoding='utf-8')
    plan = ['Plan rev: r1', 'Goal milestone: M1', *_GOAL_LINES]
    if covers is not None:
        plan.append(f'Covers requests: {covers}')
    plan += ['Frozen: none', 'Allowed paths: src/, docs/']
    (job / 'PLAN.md').write_text('\n'.join(plan) + '\n', encoding='utf-8')
    intent = ['# Intent', '']
    for name in _SECTIONS:
        intent += [f'## {name}', '', 'Agreed details.', '']
    if requests:
        intent += ['## Owner requests', '']
        intent += [f'R{i}: do the {i}th thing, verbatim.' for i in requests]
        intent.append('')
    (job / 'INTENT.md').write_text('\n'.join(intent), encoding='utf-8')
    return job


def _locks_env(tmp_path, text='# Locks registry v1\n'):
    path = tmp_path / 'locks.md'
    path.write_text(text, encoding='utf-8')
    return {**os.environ, _LOCKS_ENV: str(path)}


def test_c10_uncovered_request_refuses_exit2(tmp_path):
    env = _locks_env(tmp_path)
    job = _job(tmp_path, requests=(1, 2, 3), covers='R1, R3')
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE: R2 uncovered' in proc.stderr
    assert 'GOAL CONFIRMED' not in proc.stdout


def test_c10_uncovered_when_plan_declares_nothing(tmp_path):
    env = _locks_env(tmp_path)
    job = _job(tmp_path, requests=(1, 2), covers=None)
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE: R1 uncovered' in proc.stderr


def test_c11_full_coverage_confirms_exit0(tmp_path):
    env = _locks_env(tmp_path)
    job = _job(tmp_path, requests=(1, 2), covers='R1, R2')
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.startswith('GOAL CONFIRMED goal=')
    assert ' plan=' in proc.stdout
    state = (job / 'STATE.md').read_text(encoding='utf-8')
    assert ' locks=' in state  # confirmation binds the locks registry hash


def test_legacy_job_without_requests_still_confirms(tmp_path):
    env = _locks_env(tmp_path)
    job = _job(tmp_path)  # no R-lines in INTENT, no Covers line in PLAN
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'GOAL CONFIRMED' in proc.stdout


def test_legacy_state_without_locks_token_confirms(tmp_path):
    """Existing jobs: STATE records only goal=/plan= hashes, no locks token."""
    env = _locks_env(tmp_path)
    job = _job(tmp_path, requests=(1,), covers='R1')
    (job / 'STATE.md').write_text(
        f'Goal confirmed hash: goal={board_mod.compute_goal_hash(job)} '
        f'plan={board_mod.compute_plan_hash(job)}\n'
        'Goal confirmed at: 2026-01-01T00:00:00Z declared by muse\n'
        'Goal confirmed by: muse\n', encoding='utf-8')
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_lock_change_without_owner_words_refuses(tmp_path, monkeypatch):
    env = _locks_env(tmp_path)
    monkeypatch.setenv(_LOCKS_ENV, env[_LOCKS_ENV])
    job = _job(tmp_path)
    assert _run('confirm-goal', job, env=env).returncode == 0
    Path(env[_LOCKS_ENV]).write_text('# Locks registry v2 (changed)\n',
                                     encoding='utf-8')
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr
    assert 'lock' in proc.stderr.lower()
    # the shared goal gate refuses the other doors (init/plan/transition) too
    err = board_mod.goal_gate_error(job)
    assert err is not None and 'lock' in err.lower()


def test_lock_change_with_owner_words_proceeds(tmp_path, monkeypatch):
    env = _locks_env(tmp_path)
    monkeypatch.setenv(_LOCKS_ENV, env[_LOCKS_ENV])
    job = _job(tmp_path, approval=True)
    assert _run('confirm-goal', job, env=env).returncode == 0
    Path(env[_LOCKS_ENV]).write_text('# Locks registry v2\n', encoding='utf-8')
    proc = _run('confirm-goal', job, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    state = (job / 'STATE.md').read_text(encoding='utf-8')
    new_hash = hashlib.sha256(
        Path(env[_LOCKS_ENV]).read_bytes()).hexdigest()
    assert new_hash in state  # re-bound to the approved new locks hash
    assert board_mod.goal_gate_error(job) is None
