import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'init_project.py'
SAMPLE = ROOT / 'examples' / 'sample-project'
DOCS = ('GOAL.md', 'ROADMAP.md', 'DESIGN.md', 'DECISIONS.md', 'STATE.md')
HEADER = '| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |'
SEPARATOR = '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |'


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')


def test_init_project_creates_all_five_docs(tmp_path):
    target = tmp_path / 'proj'
    proc = _run('init-project', target)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in DOCS:
        created = target / 'docs' / name
        assert created.is_file()
        assert created.read_text(encoding='utf-8') == \
            (ROOT / 'templates' / 'project' / name).read_text(encoding='utf-8')
        assert f'created: docs/{name}' in proc.stdout


def test_init_project_rerun_existing_no_overwrite(tmp_path):
    target = tmp_path / 'proj'
    assert _run('init-project', target).returncode == 0
    goal = target / 'docs' / 'GOAL.md'
    edited = goal.read_text(encoding='utf-8') + 'owner edit\n'
    goal.write_text(edited, encoding='utf-8')
    proc = _run('init-project', target)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in DOCS:
        assert f'existing: docs/{name}' in proc.stdout
    assert goal.read_text(encoding='utf-8') == edited


def test_init_job_creates_skeleton_and_rerun_no_overwrite(tmp_path):
    target = tmp_path / 'proj'
    proc = _run('init-job', target, 'myjob')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    job = target / 'runs' / 'myjob'
    assert (job / 'PLAN.md').read_text(encoding='utf-8') == \
        (ROOT / 'templates' / 'PLAN.md').read_text(encoding='utf-8')
    assert (job / 'STATE.md').read_text(encoding='utf-8') == \
        (ROOT / 'templates' / 'STATE.md').read_text(encoding='utf-8')
    lines = (job / 'BOARD.md').read_text(encoding='utf-8').splitlines()
    assert lines[0] == '# BOARD'
    assert lines[1] == ''
    assert lines[2] == HEADER
    assert lines[3] == SEPARATOR
    for name in ('tickets', 'returns', 'evidence', 'rejected'):
        assert (job / name).is_dir()
    for name in ('PLAN.md', 'STATE.md', 'BOARD.md'):
        assert f'created: runs/myjob/{name}' in proc.stdout
    plan = job / 'PLAN.md'
    edited = plan.read_text(encoding='utf-8') + 'owner edit\n'
    plan.write_text(edited, encoding='utf-8')
    proc = _run('init-job', target, 'myjob')
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in ('PLAN.md', 'STATE.md', 'BOARD.md'):
        assert f'existing: runs/myjob/{name}' in proc.stdout
    assert plan.read_text(encoding='utf-8') == edited


def test_init_job_rejects_unsafe_job_names(tmp_path):
    target = tmp_path / 'proj'
    bad = ['..\\..\\escaped', 'C:/abs/job', str(tmp_path / 'absjob'),
           'a/b', 'job..x', '.hidden', '']
    for name in bad:
        proc = _run('init-job', target, name)
        assert proc.returncode == 2, (name, proc.stdout + proc.stderr)
        assert proc.stderr.strip(), name
    # validation happens before any mkdir: nothing written anywhere
    assert not (target / 'runs').exists()
    assert not (tmp_path / 'escaped').exists()
    assert not (tmp_path / 'absjob').exists()


def test_init_job_accepts_dotted_and_dated_names(tmp_path):
    target = tmp_path / 'proj'
    for name in ('lived-layer-2026-12-18', 'job1', 'v1.2.3'):
        proc = _run('init-job', target, name)
        assert proc.returncode == 0, (name, proc.stdout + proc.stderr)
        assert (target / 'runs' / name / 'PLAN.md').is_file()
        assert (target / 'runs' / name / 'BOARD.md').is_file()


def test_check_project_fails_on_missing_doc(tmp_path):
    target = tmp_path / 'proj'
    assert _run('init-project', target).returncode == 0
    (target / 'docs' / 'ROADMAP.md').unlink()
    proc = _run('check-project', target)
    assert proc.returncode == 1
    assert 'missing: docs/ROADMAP.md' in proc.stdout


def test_check_project_fails_on_placeholder(tmp_path):
    target = tmp_path / 'proj'
    assert _run('init-project', target).returncode == 0
    goal = target / 'docs' / 'GOAL.md'
    goal.write_text(goal.read_text(encoding='utf-8') + 'PLACEHOLDER\n',
                    encoding='utf-8')
    proc = _run('check-project', target)
    assert proc.returncode == 1
    assert 'docs/GOAL.md' in proc.stdout
    assert 'placeholder' in proc.stdout


def test_check_project_passes_sample(tmp_path):
    proc = _run('check-project', SAMPLE)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == 'OK'


def test_check_project_fails_bad_reads_heading(tmp_path):
    target = tmp_path / 'proj'
    shutil.copytree(SAMPLE / 'docs', target / 'docs')
    plan_dir = target / 'runs' / 'job1'
    plan_dir.mkdir(parents=True)
    (plan_dir / 'PLAN.md').write_text(
        '# PLAN\nReads:\n- docs/DESIGN.md#NoSuchHeading\n', encoding='utf-8')
    proc = _run('check-project', target)
    assert proc.returncode == 1
    assert 'docs/DESIGN.md#NoSuchHeading' in proc.stdout
    assert 'missing heading' in proc.stdout

def test_check_project_rejects_goal_and_design_placeholders(tmp_path):
    target = tmp_path / 'proj'
    shutil.copytree(SAMPLE / 'docs', target / 'docs')
    for name in ('GOAL.md', 'DESIGN.md'):
        doc = target / 'docs' / name
        original = doc.read_text(encoding='utf-8')
        doc.write_text(original + '\n<PROJECT_NAME>\n', encoding='utf-8')
        proc = _run('check-project', target)
        assert proc.returncode == 1, (name, proc.stdout)
        assert name in proc.stdout and 'placeholder' in proc.stdout
        doc.write_text(original, encoding='utf-8')
    assert _run('check-project', target).returncode == 0


def test_check_project_allows_lowercase_prose_tokens(tmp_path):
    target = tmp_path / 'proj'
    shutil.copytree(SAMPLE / 'docs', target / 'docs')
    design = target / 'docs' / 'DESIGN.md'
    design.write_text(
        design.read_text(encoding='utf-8')
        + '\nAttempt <n> of 2 in runs/<job>/\n', encoding='utf-8')
    proc = _run('check-project', target)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == 'OK'


def test_check_project_fails_on_fresh_init_project(tmp_path):
    target = tmp_path / 'proj'
    assert _run('init-project', target).returncode == 0
    proc = _run('check-project', target)
    assert proc.returncode == 1
    assert 'placeholder' in proc.stdout


def test_check_project_fails_bad_ticket_read_ref(tmp_path):
    target = tmp_path / 'proj'
    shutil.copytree(SAMPLE / 'docs', target / 'docs')
    tdir = target / 'runs' / 'job1' / 'tickets'
    tdir.mkdir(parents=True)
    (tdir / 'WP-001.md').write_text('# WP-001\nRead:\n- docs/DESIGN.md#Nope\n', encoding='utf-8')
    proc = _run('check-project', target)
    assert proc.returncode == 1, proc.stdout
    assert 'missing heading' in proc.stdout
