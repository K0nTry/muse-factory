"""WP-09: close-check hunts only this job's leftovers; plan-proof.

C-16: a fixture job whose T3 thread survives prints `FLAG leftover thread <id>`
and exits 1; a clean fixture prints `OK` and exits 0. Close-check re-proves the
packages first, archives the job's branches to a git bundle, deletes only the
threads/worktrees/branches the door opened for THIS job, then scans.
C-17: `board.py plan-proof` prints `PLAN-CALL PROVEN template=.. prompt=..
plan=.. thread=..` (exit 0) and `MISMATCH` (exit 1) after a one-byte template
change.

Everything runs on fixtures under tmp_path. The T3 thread list/delete and the
Task Scheduler are env seams (FACTORY_T3_LIST_FILE, FACTORY_T3_DELETE_CMD,
FACTORY_SCHED_LIST_FILE): no test here touches the real T3, scheduler,
worktrees or branches, and the real job runs/factory-final is never opened.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import test_real_path as rp  # frozen happy-path helpers (plan/ticket/return text)

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
THREAD = 'thr-wp01'
DELETE_THREAD = (
    'import json, os, sys\n'
    'p = os.environ["FACTORY_T3_LIST_FILE"]\n'
    'ids = [i for i in json.load(open(p)) if i != sys.argv[1]]\n'
    'json.dump(ids, open(p, "w"))\n')


def _board(*args, env=None, cwd=None):
    return subprocess.run([sys.executable, str(BOARD), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', env=env, cwd=cwd)


def _env(tmp_path, threads=(THREAD,), deleter=True, sched=''):
    """Hermetic seam env: fixture T3 list/delete and an empty fixture scheduler."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('FACTORY_T3_', 'FACTORY_SCHED_'))}
    env['FACTORY_COOLING_STUB'] = 'allow'
    env['FACTORY_T3_THREAD_ID'] = THREAD
    listing = tmp_path / 't3-threads.json'
    listing.write_text(json.dumps(list(threads)), encoding='utf-8')
    env['FACTORY_T3_LIST_FILE'] = str(listing)
    if deleter:
        script = tmp_path / 'delete_thread.py'
        script.write_text(DELETE_THREAD, encoding='utf-8')
        env['FACTORY_T3_DELETE_CMD'] = json.dumps([sys.executable, str(script)])
    sched_file = tmp_path / 'schtasks.csv'
    sched_file.write_text(sched, encoding='utf-8')
    env['FACTORY_SCHED_LIST_FILE'] = str(sched_file)
    return env


def _done_job(tmp_path, env):
    """A real DONE job: dispatched through the door (worktree + thread),
    committed in the lane worktree, Return written, `accept` exit 0."""
    job = tmp_path / 'runs' / 'job1'
    job.mkdir(parents=True)
    plan = job / 'PLAN.md'
    plan.write_text(rp._plan_text(), encoding='utf-8')
    (job / 'GOAL-REQUEST.md').write_text(rp.GOAL_REQUEST, encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(
        encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{h}\n\nAgreed details.\n' for h in headings
                  if h.startswith('## ')), encoding='utf-8')
    assert _board('confirm-goal', job, env=env).returncode == 0
    assert _board('init', '--plan', plan, job, env=env).returncode == 0
    (job / 'tickets').mkdir()
    (job / 'tickets' / 'WP-01.md').write_text(rp._ticket_text(), encoding='utf-8')
    rp._gsd_trace(job, 'WP-01')
    assert _board('reconcile', job, env=env).returncode == 0
    repo = tmp_path / 'repo'
    repo.mkdir()
    rp._git(repo, 'init', '-q', '-b', 'main')
    (repo / 'impl.py').write_text('VALUE = 1\n', encoding='utf-8')
    base = rp._commit(repo, 'base')
    wt = tmp_path / 'lane-wt'
    proc = _board('dispatch', job, 'WP-01', '--repo', repo, '--worktree', wt,
                  '--branch', rp.BRANCH, env=env)
    assert proc.returncode == 0, rp._out(proc)
    (wt / 'impl.py').write_text('VALUE = 2\n', encoding='utf-8')
    rp._git(wt, 'add', 'impl.py')  # not .opencode/ (door-written, untracked)
    rp._git(wt, 'commit', '-q', '-m', 'set VALUE to 2')
    head = rp._git(wt, 'rev-parse', 'HEAD')
    ret = job / 'returns' / 'WP-01.md'
    ret.parent.mkdir()
    ret.write_text(rp._return_text(base, head, ['ok']), encoding='utf-8')
    proc = _board('accept', job, 'WP-01', env=env)
    assert proc.returncode == 0, rp._out(proc)
    return job, repo, wt


def _branches(repo):
    return rp._git(repo, 'branch', '--format=%(refname:short)').split()


def test_clean_fixture_prints_ok_archives_and_deletes_only_this_jobs(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    rp._git(repo, 'branch', 'foreign')  # not opened by this job
    foreign_wt = tmp_path / 'foreign-wt'
    rp._git(repo, 'worktree', 'add', '-q', '-b', 'foreign-lane', str(foreign_wt))
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 0 and proc.stdout.strip() == 'OK', rp._out(proc)
    bundle = job / 'archive' / 'work-wp-01.bundle'
    assert bundle.is_file()
    assert rp._git(repo, 'bundle', 'verify', str(bundle)) is not None
    assert not wt.exists() and rp.BRANCH not in _branches(repo)
    assert {'main', 'foreign', 'foreign-lane'} <= set(_branches(repo))
    assert foreign_wt.is_dir()
    assert json.loads((tmp_path / 't3-threads.json').read_text()) == []


def test_surviving_thread_is_flagged_exit_1(tmp_path):
    env = _env(tmp_path, deleter=False)
    job, repo, wt = _done_job(tmp_path, env)
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 1, rp._out(proc)
    assert f'FLAG leftover thread {THREAD}' in proc.stdout
    assert (job / 'archive' / 'work-wp-01.bundle').is_file()  # archived anyway


def test_unverifiable_threads_never_read_as_clean(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    del env['FACTORY_T3_LIST_FILE']
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 1, rp._out(proc)
    assert f'FLAG leftover thread {THREAD} (cannot verify' in proc.stdout


def test_second_close_check_reproves_from_the_bundle(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    assert _board('reconcile', job, '--close-check', env=env).returncode == 0
    assert not wt.exists()
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 0 and proc.stdout.strip() == 'OK', rp._out(proc)


def test_unproven_job_is_not_cleaned(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    ticket = job / 'tickets' / 'WP-01.md'
    ticket.write_text(ticket.read_text(encoding='utf-8') + '\nextra\n',
                      encoding='utf-8')
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 1, rp._out(proc)
    assert 'ticket hash differs' in proc.stdout
    assert wt.is_dir() and rp.BRANCH in _branches(repo)  # nothing deleted
    assert not (job / 'archive').exists()


def test_dirty_tracked_worktree_is_kept_and_flagged(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    (wt / 'impl.py').write_text('VALUE = 3\n', encoding='utf-8')  # uncommitted
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 1, rp._out(proc)
    assert f'FLAG leftover worktree {wt}' in proc.stdout
    assert wt.is_dir()


def _task_row(name, command):
    cells = ['HOST', f'\\{name}', 'N/A', 'Ready', 'Interactive', 'N/A', '0',
             'me', command]
    return ','.join(f'"{c}"' for c in cells) + '\n'


def test_scheduler_task_for_this_job_is_flagged(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    sched = _task_row('MuseFactory-Job1-Tick',
                      f'python watch.py --tick {job.resolve()}')
    Path(env['FACTORY_SCHED_LIST_FILE']).write_text(sched, encoding='utf-8')
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 1, rp._out(proc)
    assert 'FLAG leftover task MuseFactory-Job1-Tick' in proc.stdout


def test_scheduler_tasks_of_other_jobs_are_ignored(tmp_path):
    env = _env(tmp_path)
    job, repo, wt = _done_job(tmp_path, env)
    sched = (_task_row('Other-Tick', f'python watch.py --tick {job.resolve()}0')
             + _task_row('Muse-Open-T3', 'C:\\old\\open.cmd'))
    Path(env['FACTORY_SCHED_LIST_FILE']).write_text(sched, encoding='utf-8')
    proc = _board('reconcile', job, '--close-check', env=env)
    assert proc.returncode == 0 and proc.stdout.strip() == 'OK', rp._out(proc)


def test_close_check_never_uses_wakeup_protocol_as_proof():
    source = BOARD.read_text(encoding='utf-8').lower()
    assert 'wakeup' not in source and 'proof_check' not in source


def _plan_call(tmp_path, template_text='# plan template\nline two\n'):
    job = tmp_path / 'pjob'
    job.mkdir()
    (job / 'PLAN.md').write_text('# PLAN\nGoal: x\n', encoding='utf-8')
    template = tmp_path / 'template.md'
    template.write_text(template_text, encoding='utf-8')
    prompt = tmp_path / 'prompt.txt'
    prompt.write_text(f'Owner words: do x.\n{template_text}\nAnswer in PLAN form.\n',
                      encoding='utf-8')
    return job, template, prompt


def test_plan_proof_proven_then_mismatch_after_one_byte_change(tmp_path):
    job, template, prompt = _plan_call(tmp_path)
    proc = _board('plan-proof', job, '--template', template, '--prompt', prompt,
                  '--thread', 'thr-plan', '--record')
    assert proc.returncode == 0, rp._out(proc)
    proc = _board('plan-proof', job, '--template', template)
    assert proc.returncode == 0, rp._out(proc)
    import re
    assert re.fullmatch(r'PLAN-CALL PROVEN template=[0-9a-f]{12} '
                        r'prompt=[0-9a-f]{12} plan=[0-9a-f]{12} thread=thr-plan',
                        proc.stdout.strip()), proc.stdout
    template.write_text('# plan template\nline twO\n', encoding='utf-8')  # 1 byte
    proc = _board('plan-proof', job, '--template', template)
    assert proc.returncode == 1 and proc.stdout.startswith('MISMATCH'), rp._out(proc)
    assert 'template' in proc.stdout


def test_plan_proof_plan_edit_after_the_call_is_a_mismatch(tmp_path):
    job, template, prompt = _plan_call(tmp_path)
    assert _board('plan-proof', job, '--template', template, '--prompt', prompt,
                  '--thread', 'thr-plan', '--record').returncode == 0
    (job / 'PLAN.md').write_text('# PLAN\nGoal: changed\n', encoding='utf-8')
    proc = _board('plan-proof', job, '--template', template)
    assert proc.returncode == 1 and 'MISMATCH' in proc.stdout and 'plan' in proc.stdout


def test_plan_proof_prompt_without_the_template_is_refused(tmp_path):
    job, template, prompt = _plan_call(tmp_path)
    prompt.write_text('A prompt that never used the template.\n', encoding='utf-8')
    proc = _board('plan-proof', job, '--template', template, '--prompt', prompt,
                  '--thread', 'thr-plan', '--record')
    assert proc.returncode == 1 and 'MISMATCH' in proc.stdout
    proc = _board('plan-proof', job, '--template', template)
    assert proc.returncode == 2  # nothing was recorded


def test_plan_proof_without_a_recorded_call_exits_2(tmp_path):
    job, template, _prompt = _plan_call(tmp_path)
    proc = _board('plan-proof', job, '--template', template)
    assert proc.returncode == 2 and 'no plan call recorded' in proc.stderr


def test_plan_proof_default_template_is_the_fable_template(tmp_path):
    job, _template, _prompt = _plan_call(tmp_path)
    fable = (ROOT / 'optional' / 'pi' / 'templates' / 'plan-mode-fable.md')
    prompt = tmp_path / 'fable-prompt.txt'
    prompt.write_text('Goal.\n' + fable.read_text(encoding='utf-8'),
                      encoding='utf-8')
    assert _board('plan-proof', job, '--prompt', prompt, '--thread', 't1',
                  '--record').returncode == 0
    proc = _board('plan-proof', job)
    assert proc.returncode == 0 and proc.stdout.startswith('PLAN-CALL PROVEN')
