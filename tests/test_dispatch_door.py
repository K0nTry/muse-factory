"""WP-06 door fixtures: board.py dispatch (worktree + T3 thread + fence).

Offline only: the T3 opener and the cooling picture are stub seams driven by
env (`FACTORY_T3_THREAD_ID` / `FACTORY_T3_STUB`, `FACTORY_COOLING_STUB`);
no test here may make a real T3 or network call.
"""
import os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import predispatch, store
from ticket_lint import canonical_rules

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
GOAL_LINES = ['Goal: ship the thing',
              'Done means: the thing works and the tests pass',
              'Not-count example: code merged without passing tests']
EMBER = 'opencode/muse-ember-1.1-free'


def _run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, str(BOARD), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=cwd, env=env)


def _git(repo, *args):
    proc = subprocess.run(['git', '-c', 'user.name=test',
                           '-c', 'user.email=test@example.invalid',
                           '-c', 'commit.gpgsign=false', *args],
                          cwd=repo, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _gsd_trace(job, wp):
    edir = job / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f'gsd-load-{wp}.txt').write_text(
        'GSD PROVEN skill=gsd-fast path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n',
        encoding='utf-8')


def _ticket(job, wp, model=EMBER, lane='builder', skills=None):
    tdir = job / 'tickets'
    tdir.mkdir(parents=True, exist_ok=True)
    lines = [f'# {wp}', 'Goal: goal text', 'Milestone: M1', 'Plan rev: r1',
             'Difficulty: S', 'Harness: opencode', f'Lane: {lane}',
             f'Model: {model}', 'Effort: max', 'Paid: no',
             'Approval: not-required', 'Depends on: none', 'May touch:',
             '- src/a.py', 'Tasks:', '1. do it', 'Gate: python -m pytest -q',
             'Checks:', '- C-01: check text']
    if skills:
        lines.append(f'Skills: {skills}')
    lines += canonical_rules(lane).splitlines()
    (tdir / f'{wp}.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    if lane == 'builder':
        _gsd_trace(job, wp)


def _wp_section(wp):
    return [f'### {wp}: title', 'Milestone: M1', 'Goal: goal text',
            'Difficulty: S', 'Depends on: none', 'May touch:', '- src/a.py',
            'Tasks:', '1. do it', 'Gate: python -m pytest -q', 'Checks:',
            'C-01: check text']


def _job(tmp_path, specs):
    job = tmp_path / 'job'
    job.mkdir(parents=True)
    lines = ['# PLAN', 'Plan rev: r1', 'Goal milestone: M1',
             'Design anchors: docs/arch.md', *GOAL_LINES, 'Frozen: none',
             'Allowed paths: src/, docs/']
    for wp, *_ in specs:
        lines += _wp_section(wp)
    (job / 'PLAN.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (job / 'GOAL-REQUEST.md').write_text(
        'Please ship the thing: it works and tests pass.\n', encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{line}\n\nAgreed details.\n' for line in headings
                  if line.startswith('## ')), encoding='utf-8')
    for spec in specs:
        _ticket(job, spec[0], **spec[1])
    proc = _run('init', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    proc = _run('confirm-goal', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return job


def _repo(tmp_path, ask=False):
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'src').mkdir()
    (repo / 'src' / 'a.py').write_text('VALUE = 1\n', encoding='utf-8')
    if ask:
        cfg = repo / '.opencode'
        cfg.mkdir()
        (cfg / 'opencode.json').write_text(
            '{"permission": {"bash": "ask"}}\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    return repo


def _dispatch(job, wp, repo, worktree, cooling='allow', thread=True, extra=()):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('FACTORY_T3_') and k != 'FACTORY_COOLING_STUB'}
    env['FACTORY_COOLING_STUB'] = cooling
    if thread:
        env['FACTORY_T3_THREAD_ID'] = f'thread-{wp.lower()}'
    args = ['dispatch', job, wp, '--repo', repo, '--worktree', worktree, *extra]
    return _run(*args, env=env)


def _events(job, etype=None, wp=None):
    return [e for e in store.read_events(job)
            if (etype is None or e.get('type') == etype)
            and (wp is None or e.get('wp') == wp)]


def _row(job, wp):
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if line.startswith(f'| {wp} |'):
            return [c.strip() for c in line.strip('|').split('|')]
    raise AssertionError(f'no row {wp}')


def test_dispatch_allow_creates_worktree_thread_event_and_logs(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path)
    wt = tmp_path / 'wt-wp001'
    proc = _dispatch(job, 'WP-001', repo, wt)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert wt.is_dir()
    assert _git(wt, 'rev-parse', '--is-inside-work-tree') == 'true'
    cfg = wt / '.opencode' / 'opencode.json'
    assert cfg.is_file(), 'dispatch must write allow/deny-only permission config'
    assert 'ask' not in cfg.read_text(encoding='utf-8')
    ev = _events(job, 'dispatched', 'WP-001')
    assert ev and ev[-1].get('thread_id') == 'thread-wp-001'
    assert ev[-1].get('model') == EMBER
    perms = ev[-1].get('permissions') or {}
    assert perms.get('runtimeMode') == 'full-access'
    assert perms.get('interactionMode') == 'default'
    assert _row(job, 'WP-001')[1] == 'RUNNING'
    log = (job / 'predispatch.log').read_text(encoding='utf-8')
    assert 'ticket=WP-001' in log and 'decision=ALLOW' in log


def test_cooling_blocks_no_attempt_no_thread(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path)
    proc = _dispatch(job, 'WP-001', repo, tmp_path / 'wt', cooling='block')
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 'cooling' in (proc.stdout + proc.stderr).lower()
    assert _events(job, 'dispatched', 'WP-001') == []
    assert len(_events(job, 'usage_hit', 'WP-001')) == 1
    assert 'decision=BLOCK' in (job / 'predispatch.log').read_text(encoding='utf-8')


def test_ask_in_worktree_config_blocks(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path, ask=True)
    proc = _dispatch(job, 'WP-001', repo, tmp_path / 'wt')
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 'ask' in (proc.stdout + proc.stderr).lower()
    assert _events(job, 'dispatched', 'WP-001') == []


def test_runtime_mode_not_full_access_blocks(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path)
    proc = _dispatch(job, 'WP-001', repo, tmp_path / 'wt',
                     extra=('--runtime-mode', 'read-only'))
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert _events(job, 'dispatched', 'WP-001') == []


def test_non_ember_orchestrator_allows(tmp_path):
    # Stations are roles; no model is forced for the orchestrator station.
    job = _job(tmp_path, [('WP-001', {'lane': 'orchestrator',
                                       'model': 'opencode/qwen3-coder-free',
                                       'skills': 'fable-loop'})])
    repo = _repo(tmp_path)
    proc = _dispatch(job, 'WP-001', repo, tmp_path / 'wt')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _events(job, 'dispatched', 'WP-001') != []


def test_second_builder_same_file_blocks_and_loser_patch_saved(tmp_path):
    # Both tickets touch src/a.py: file conflict blocks the second dispatch
    # on every path (door included), whichever models the owner chose.
    job = _job(tmp_path, [
        ('WP-001', {'model': 'opencode/qwen3-coder-free'}),
        ('WP-002', {'model': 'openrouter/qwen/qwen3-coder:free'}),
    ])
    repo = _repo(tmp_path)
    wt1 = tmp_path / 'wt1'
    proc = _dispatch(job, 'WP-001', repo, wt1)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    wt2 = tmp_path / 'wt2'
    _git(repo, 'worktree', 'add', '-q', '-b', 'work/wp-002', str(wt2))
    (wt2 / 'src' / 'a.py').write_text('VALUE = 99\n', encoding='utf-8')
    proc = _dispatch(job, 'WP-002', repo, wt2)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 'file conflict' in (proc.stdout + proc.stderr).lower()
    patch = job / 'rejected' / 'WP-002-loser.patch'
    assert patch.is_file(), 'loser-lane work must be saved under rejected/'
    assert 'VALUE = 99' in patch.read_text(encoding='utf-8')


def test_second_builder_same_provider_blocks_door(tmp_path):
    job = _job(tmp_path, [
        ('WP-001', {'model': 'vendor/model-a-free'}),
        ('WP-002', {'model': 'vendor/model-b-free'}),
    ])
    _ticket(job, 'WP-001', model='vendor/model-a-free')
    _ticket(job, 'WP-002', model='vendor/model-b-free')
    rows = (job / 'BOARD.md').read_text(encoding='utf-8')
    rows = rows.replace('| WP-001 | TODO |', '| WP-001 | RUNNING |')
    (job / 'BOARD.md').write_text(rows, encoding='utf-8')
    policy = tmp_path / 'policy.yaml'
    policy.write_text(
        'free_models: [vendor/model-a-free, vendor/model-b-free]\n',
        encoding='utf-8')
    decision, reasons, _f = predispatch.check(job, 'WP-002', policy=policy,
                                              door=True)
    assert decision == 'BLOCK'
    assert any('second builder on provider vendor' in r for r in reasons), reasons
    # Outside the door the provider rule does not fire (transition unchanged).
    decision2, reasons2, _f2 = predispatch.check(job, 'WP-002', policy=policy)
    assert not any('provider vendor' in r for r in reasons2), reasons2


def test_usage_hit_dispatches_do_not_count_toward_attempt_cap(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    for i in range(2):
        store.append(job, {'type': 'dispatched', 'wp': 'WP-001',
                           'usage_hit': True, 'model': EMBER,
                           'ts': f'2026-01-01T00:0{i}:00Z'})
    decision, reasons, _f = predispatch.check(job, 'WP-001')
    assert decision == 'ALLOW', reasons


def test_three_usage_hits_need_muse_decision_and_never_count(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path)
    wt = tmp_path / 'wt'
    with open(job / 'STATE.md', 'a', encoding='utf-8') as fh:
        fh.write('# STATE\n')
    for _ in range(3):
        proc = _dispatch(job, 'WP-001', repo, wt, cooling='block')
        assert proc.returncode == 3, proc.stdout + proc.stderr
    assert _events(job, 'dispatched', 'WP-001') == []
    assert len(_events(job, 'usage_hit', 'WP-001')) == 3
    assert 'Muse decision required' in (job / 'STATE.md').read_text(encoding='utf-8')
    proc = _dispatch(job, 'WP-001', repo, wt, cooling='allow')
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 'muse decision' in (proc.stdout + proc.stderr).lower()
    proc = _dispatch(job, 'WP-001', repo, wt, cooling='allow',
                     extra=('--muse-decision', 'rotate model and resume'))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _events(job, 'muse_decision', 'WP-001')
    ev = _events(job, 'dispatched', 'WP-001')
    assert ev and ev[-1].get('attempt') == 1


def test_dispatch_without_thread_opener_blocks_offline(tmp_path):
    job = _job(tmp_path, [('WP-001', {})])
    repo = _repo(tmp_path)
    proc = _dispatch(job, 'WP-001', repo, tmp_path / 'wt', thread=False)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert 't3' in (proc.stdout + proc.stderr).lower()
    assert _events(job, 'dispatched', 'WP-001') == []
