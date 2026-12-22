"""WP-90 proof modes: `Work range` (work already committed) and `Records: yes`
(untracked job records). Each case runs real board.py commands in a temp repo
and asserts the exit code and the reason text. Anything not proven as written
is rejected (fail closed)."""
import hashlib
import sys

from test_board import ROOT, _git, _load_store, _plan_text, _run, _ticket, _write_plan

sys.path.insert(0, str(ROOT / 'scripts'))

WP = 'WP-001'
BRANCH = 'work/wp-001'
GATE = 'python gate_check.py'
GATE_SRC = ('import pathlib, sys\n'
            "sys.exit(0 if pathlib.Path('src/a.py').read_text(encoding='utf-8').strip() == 'VALUE = 2' else 1)\n")
RECORD = 'runs/job/evidence/notes.md'
RECORD_GATE_SRC = ('import pathlib, sys\n'
                   f"p = pathlib.Path('{RECORD}')\n"
                   "sys.exit(0 if p.is_file() and p.read_text(encoding='utf-8').strip() == 'DONE' else 1)\n")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _commit(repo, files, message):
    for path, text in files.items():
        _write(repo / path, text)
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', message)
    return _git(repo, 'rev-parse', 'HEAD')


def _repo(tmp_path, gate_src=GATE_SRC):
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    return repo, _commit(repo, {'gate_check.py': gate_src, 'README.md': 'base\n'}, 'base')


def _range_work(tmp_path):
    """Base commit, then the work committed on the dispatch branch."""
    repo, base = _repo(tmp_path)
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    tip = _commit(repo, {'src/a.py': 'VALUE = 2\n'}, 'work')
    return repo, base, tip


def _records(tmp_path):
    """Records fixture: the job folder lives inside the repo, untracked."""
    repo, base = _repo(tmp_path, gate_src=RECORD_GATE_SRC)
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    job = repo / 'runs' / 'job'
    _setup(job, [RECORD], ['Records: yes'])
    return repo, base, job


def _setup(job, may, mode_lines=()):
    """Plan and ticket through the canonical path; mode lines go into the
    ticket header, before `May touch:`."""
    spec = dict(wp=WP, may=tuple(may), gate=GATE, checks=('C-01',))
    plan = _write_plan(job, _plan_text([spec]))
    assert _run('init', job, '--plan', plan).returncode == 0
    _ticket(job, WP, may=tuple(may), gate=GATE, checks=['C-01'], plan_rev='r1')
    ticket = job / 'tickets' / f'{WP}.md'
    head, _sep, rest = ticket.read_text(encoding='utf-8').partition('May touch:')
    ticket.write_text(head + ''.join(f'{line}\n' for line in mode_lines)
                      + 'May touch:' + rest, encoding='utf-8')


def _dispatch(job, repo):
    proc = _run('transition', job, WP, 'RUNNING', '--owner', 'b1', cwd=repo)
    assert proc.returncode == 0, _out(proc)


def _return(job, branch, base, head, files):
    lines = ['# Return WP-001', 'STATUS: PASS', 'Attempt: 1 of 2',
             f'Identity: branch={branch} base={base} head={head}',
             'Skills: unlazy=loaded ponytail=lite gsd=core:gsd-fast session=ses-test-fixture',
             'Commits:', f'- {head} work', f'Gate: {GATE}', 'exit=0', 'passed',
             'Checks:', f'- C-01: PASS {GATE} exit=0', 'Files:',
             *[f'- {path}' for path in files], 'UNCHECKED: none',
             'Notes: proof fixture.']
    _write(job / 'returns' / f'{WP}.md', '\n'.join(lines) + '\n')


def _accept(job, repo):
    return _run('accept', job, WP, cwd=repo)


def _close(job):
    return _run('reconcile', job, '--close-check')


def _out(proc):
    return proc.stdout + proc.stderr


# Range mode (spec 1-10)

def test_range_1_good_accept_and_close_check(tmp_path):
    repo, base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 0, _out(proc)
    assert 'ACCEPT' in proc.stdout
    proc = _close(job)
    assert proc.returncode == 0, _out(proc)


def test_range_2_rejects_tip_not_ancestor_of_head(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, 'checkout', '-q', '-b', 'side')
    tip = _commit(repo, {'src/a.py': 'VALUE = 2\n'}, 'side work')
    _git(repo, 'checkout', '-q', '-b', BRANCH, base)
    head = _commit(repo, {'README.md': 'other\n'}, 'unrelated work')
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, head, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'not an ancestor of head' in _out(proc)


def test_range_3_rejects_file_outside_may_touch(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    tip = _commit(repo, {'src/a.py': 'VALUE = 2\n', 'other.txt': 'extra\n'}, 'work')
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'files outside May touch: other.txt' in _out(proc)


def test_range_4_rejects_gate_already_green_on_base(tmp_path):
    repo, base = _repo(tmp_path, gate_src='import sys\nsys.exit(0)\n')
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    tip = _commit(repo, {'src/a.py': 'VALUE = 2\n'}, 'work')
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'NOT RED ON BASE' in _out(proc)


def test_range_5_rejects_gate_red_on_head(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    tip = _commit(repo, {'src/a.py': 'VALUE = 1\n'}, 'work')
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'NOT GREEN ON HEAD' in _out(proc)


def test_range_6_rejects_lane_commit_after_dispatch(tmp_path):
    repo, base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    lane = _commit(repo, {'lane.txt': 'lane\n'}, 'lane commit after dispatch')
    _return(job, BRANCH, base, lane, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'lane committed after dispatch' in _out(proc)


def test_range_7_rejects_wrong_identity_base(tmp_path):
    repo, base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, tip, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'Return Identity base' in _out(proc)


def test_range_8_rejects_empty_range(tmp_path):
    repo, _base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {tip}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, tip, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'empty Work range' in _out(proc)


def test_range_9_rejects_malformed_work_range(tmp_path):
    repo, base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip[:12]}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'malformed Work range' in _out(proc)


def test_range_10_close_check_refuses_forged_accepted_event(tmp_path):
    repo, base, tip = _range_work(tmp_path)
    job = tmp_path / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    assert _accept(job, repo).returncode == 0
    ticket_sha = hashlib.sha256((job / 'tickets' / f'{WP}.md').read_bytes()).hexdigest()
    _load_store().append(job, {'type': 'accepted', 'wp': WP, 'repo': str(repo),
                               'branch': BRANCH, 'base': tip, 'head': tip,
                               'range_tip': tip, 'ticket': ticket_sha,
                               'files': ['src/a.py'], 'base_exit': 1,
                               'head_exit': 0, 'ts': '2026-12-22T00:00:00+00:00'})
    proc = _close(job)
    assert proc.returncode == 1, _out(proc)
    assert 'differs from the Work range base' in proc.stdout


# Records mode (spec 11-16)

def test_records_11_good_accept_and_close_check(tmp_path):
    repo, base, job = _records(tmp_path)
    _dispatch(job, repo)
    _write(repo / RECORD, 'DONE\n')
    _return(job, BRANCH, base, base, [RECORD])
    proc = _accept(job, repo)
    assert proc.returncode == 0, _out(proc)
    assert 'ACCEPT' in proc.stdout
    proc = _close(job)
    assert proc.returncode == 0, _out(proc)


def test_records_12_rejects_gate_green_before_dispatch(tmp_path):
    repo, base, job = _records(tmp_path)
    _write(repo / RECORD, 'DONE\n')
    _dispatch(job, repo)
    _return(job, BRANCH, base, base, [RECORD])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'already green before dispatch' in _out(proc)


def test_records_13_rejects_record_unchanged_since_dispatch(tmp_path):
    repo, base, job = _records(tmp_path)
    _write(repo / RECORD, 'TODO\n')
    _dispatch(job, repo)
    _return(job, BRANCH, base, base, [RECORD])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'unchanged since dispatch' in _out(proc)


def test_records_14_rejects_missing_record(tmp_path):
    repo, base, job = _records(tmp_path)
    _dispatch(job, repo)
    _return(job, BRANCH, base, base, [RECORD])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'is missing' in _out(proc)


def test_records_15_rejects_record_tracked_by_git(tmp_path):
    repo, base, job = _records(tmp_path)
    _dispatch(job, repo)
    _write(repo / RECORD, 'DONE\n')
    _git(repo, 'add', RECORD)
    _return(job, BRANCH, base, base, [RECORD])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'tracked by git' in _out(proc)


def test_records_16_close_check_refuses_record_edited_after_accept(tmp_path):
    repo, base, job = _records(tmp_path)
    _dispatch(job, repo)
    _write(repo / RECORD, 'DONE\n')
    _return(job, BRANCH, base, base, [RECORD])
    assert _accept(job, repo).returncode == 0
    _write(repo / RECORD, 'CHANGED\n')
    proc = _close(job)
    assert proc.returncode == 1, _out(proc)
    assert 'changed after accept' in proc.stdout


# Normal packages (spec 17) and the header parser

def test_normal_17_still_rejects_base_equal_head(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, 'checkout', '-q', '-b', BRANCH)
    job = tmp_path / 'job'
    _setup(job, ['README.md'])
    _dispatch(job, repo)
    _return(job, BRANCH, base, base, ['README.md'])
    proc = _accept(job, repo)
    assert proc.returncode == 1, _out(proc)
    assert 'degenerate' in _out(proc)


def test_proof_mode_fails_closed():
    import return_check
    sha_a, sha_b = 'a' * 40, 'b' * 40
    may = '\nMay touch:\n- src/a.py\n'
    assert return_check.proof_mode('Goal: x' + may) == ('normal', None)
    assert return_check.proof_mode('Records: yes' + may) == ('records', None)
    assert return_check.proof_mode(f'Work range: {sha_a}..{sha_b}' + may) == (
        'range', (sha_a, sha_b))
    for header in ('Records: yes\nRecords: yes',
                   f'Records: yes\nWork range: {sha_a}..{sha_b}',
                   'Records: no',
                   f'Work range: {sha_a}..{sha_b.upper()}',
                   'Work range: abc..def'):
        mode, message = return_check.proof_mode(header + may)
        assert mode == 'error' and message, header


# Lane worktree removed before close-check (spec 18-20)

def _lane_range_work(tmp_path):
    """Range work committed on a linked lane worktree; the lane commits nothing
    after dispatch. Returns (repo, lane, base, tip)."""
    repo, base = _repo(tmp_path)
    lane = tmp_path / 'lane'
    _git(repo, 'worktree', 'add', '-q', '-b', BRANCH, str(lane), base)
    tip = _commit(lane, {'src/a.py': 'VALUE = 2\n'}, 'work')
    return repo, lane, base, tip


def test_range_18_close_check_reproves_after_lane_worktree_removed(tmp_path):
    repo, lane, base, tip = _lane_range_work(tmp_path)
    job = repo / 'runs' / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, lane)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    proc = _accept(job, lane)
    assert proc.returncode == 0, _out(proc)
    _git(repo, 'worktree', 'remove', '--force', str(lane))
    proc = _close(job)
    assert proc.returncode == 0, _out(proc)
    assert proc.stdout.strip() == 'OK', _out(proc)


def test_range_19_close_check_refuses_when_job_repo_lacks_the_commits(tmp_path):
    repo, lane, base, tip = _lane_range_work(tmp_path)
    other = tmp_path / 'other'
    other.mkdir()
    _git(other, 'init', '-q')
    _commit(other, {'notes.txt': 'unrelated\n'}, 'unrelated history')
    job = other / 'runs' / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, lane)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    assert _accept(job, lane).returncode == 0
    _git(repo, 'worktree', 'remove', '--force', str(lane))
    proc = _close(job)
    assert proc.returncode == 1, _out(proc)
    assert 'not a git repo (or repo gone)' in proc.stdout


def test_range_20_close_check_refuses_return_claiming_file_outside_range(tmp_path):
    repo, lane, base, tip = _lane_range_work(tmp_path)
    job = repo / 'runs' / 'job'
    _setup(job, ['src/a.py'], [f'Work range: {base}..{tip}'])
    _dispatch(job, lane)
    _return(job, BRANCH, base, tip, ['src/a.py'])
    assert _accept(job, lane).returncode == 0
    _return(job, BRANCH, base, tip, ['src/a.py', 'other.txt'])
    _git(repo, 'worktree', 'remove', '--force', str(lane))
    proc = _close(job)
    assert proc.returncode == 1, _out(proc)
    assert 'return_check REJECT' in proc.stdout
    assert 'other.txt' in proc.stdout
