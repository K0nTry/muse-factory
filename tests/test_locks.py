"""WP-09: core/locks.md is the lock registry and these tests enforce it.

They run against the CURRENT core/locks.md, never a copy: the registry is
well-formed, every anchor it names exists and mentions what it claims, the
policy values it states are the ones the code reads, and confirm-goal binds
the registry hash (a changed registry refuses the goal gate without owner
words). Nothing here edits core/locks.md or cost_policy.yaml.
"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCKS = ROOT / 'core' / 'locks.md'
BOARD = ROOT / 'scripts' / 'board.py'
sys.path.insert(0, str(ROOT / 'scripts'))
import predispatch  # noqa: E402

LOCK_NAMES = ['Free-only', 'Max attempts', 'Cost lock',
              'Step-12', 'Pi harness', 'GSD', 'Lock binding']
FILE_RE = re.compile(r'[\w./-]+\.(?:py|md|yaml)$')


def _rows():
    rows = {}
    for line in LOCKS.read_text(encoding='utf-8').splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if (line.startswith('|') and len(cells) == 3 and cells[0] != 'Lock'
                and not set(cells[0]) <= set('-')):
            rows[cells[0]] = cells
    return rows


def test_registry_lists_every_lock_with_value_and_anchor():
    rows = _rows()
    assert list(rows) == LOCK_NAMES
    for name, (_n, value, anchor) in rows.items():
        assert value and anchor, f'{name}: empty value or anchor'


def test_every_anchor_names_existing_files_that_mention_what_it_claims():
    for name, (_n, _value, anchor) in _rows().items():
        tokens = [t.split() for t in re.findall(r'`([^`]+)`', anchor)]
        files = [p for t in tokens for p in t[:1] if FILE_RE.match(p)]
        assert files, f'{name}: anchor names no file'
        text = ''
        for rel in files:
            assert (ROOT / rel).is_file(), f'{name}: anchor file missing: {rel}'
            text += (ROOT / rel).read_text(encoding='utf-8', errors='replace')
        for t in tokens:
            for word in (t[1:] if FILE_RE.match(t[0]) else t):
                assert word in text, f'{name}: {word!r} not found in {files}'


def test_stated_values_are_the_ones_the_code_reads():
    rows = _rows()
    policy = predispatch.load_policy()
    assert policy['max_attempts'] == 2
    assert 'max 2 attempts' in rows['Max attempts'][1]
    assert 'recorded Muse decision' in rows['Max attempts'][1]
    assert 'pi' in policy['forbidden_builder_harnesses']
    assert 'never a builder harness' in rows['Pi harness'][1]
    assert 'default 1' in rows['Cost lock'][1]
    assert 'one lane per provider pool' in rows['Cost lock'][1]
    assert 'uncommitted policy change' in rows['Cost lock'][1]
    assert 'never GSD-lite' in rows['GSD'][1]
    assert '## S12 ' in (ROOT / 'docs' / 'stations.md').read_text(encoding='utf-8')
    assert 'not approved' in rows['Step-12'][1]
    low = LOCKS.read_text(encoding='utf-8').lower()
    assert 'qwen4' not in low
    assert 'orchestrator_models' not in low
    assert 'single_lane_models' not in low


def _confirmable_job(tmp_path):
    job = tmp_path / 'job'
    job.mkdir()
    (job / 'GOAL-REQUEST.md').write_text(
        'Please ship the thing: it works end to end.\n', encoding='utf-8')
    (job / 'PLAN.md').write_text('\n'.join([
        'Plan rev: r1', 'Goal milestone: M1', 'Goal: ship the thing',
        'Done means: the thing works and the tests pass',
        'Not-count example: code merged without passing tests',
        'Frozen: none', 'Allowed paths: src/, docs/']) + '\n', encoding='utf-8')
    (job / 'INTENT.md').write_text('\n'.join(
        f'## {n}\n\nAgreed details.\n' for n in (
            'Owner words', 'Goal', 'Bar', 'Must not change', 'Speed and cost',
            'Proof of done', 'Gates')), encoding='utf-8')
    return job


def _confirm(job, env):
    return subprocess.run([sys.executable, str(BOARD), 'confirm-goal', str(job)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', env=env)


def test_confirm_goal_binds_the_current_registry_hash(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != 'FACTORY_LOCKS_PATH'}
    job = _confirmable_job(tmp_path)
    proc = _confirm(job, env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    want = hashlib.sha256(LOCKS.read_bytes()).hexdigest()
    assert f'locks={want}' in (job / 'STATE.md').read_text(encoding='utf-8')


def test_a_changed_registry_refuses_the_goal_gate(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != 'FACTORY_LOCKS_PATH'}
    job = _confirmable_job(tmp_path)
    assert _confirm(job, env).returncode == 0
    changed = tmp_path / 'locks-changed.md'
    changed.write_bytes(LOCKS.read_bytes() + b'\n| Extra | no owner words | none |\n')
    env['FACTORY_LOCKS_PATH'] = str(changed)  # a copy: core/locks.md is untouched
    proc = _confirm(job, env)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'GOAL GATE:' in proc.stderr and 'lock' in proc.stderr.lower()
