"""Phase 6 judge bypass tests.

These tests define the expected post-Phase-5/6 behavior. On the unfixed base
(0b9853e) they FAIL (red) for the bypass reason stated in each test name and
docstring, with one deliberate exception:

- test_2_docs_referenced_scripts_exist is GREEN on 0b9853e because every
  script the docs name still exists. It turns RED once Phase 5 deletes
  run_ledger.py / run_report.py / wiring_check.py / daily_state.py, until the
  docs stop naming them (README.md, docs/stations.md, docs/demo-script.md,
  docs/run-ledger.md today).

Phase 6 base is the Phase 5 head, so test 2 is red there by design.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ABSENT_DOCS = ('docs/run-log.md', 'docs/commercial-pack.md',
               'docs/metrics-hypotheses.md')
DOC_NAMES = ('README.md', 'TRUST.md', 'ONBOARD.md', 'AGENTS.md')
DOC_FOLDERS = (('core', '*.md'), ('docs', '*.md'), ('docs/factory-v1', '*.md'),
               ('optional/pi', 'README.md'), ('optional/pi/templates', '*.md'))
SKELETON_LINE = re.compile(r'^\s*-?\s*May touch:\s*$', re.M)


def _read(path):
    return Path(path).read_text(encoding='utf-8')


def _doc_files(root):
    """Docs whose backticked script tokens Phase 6 must keep true."""
    root = Path(root)
    files = [root / name for name in DOC_NAMES if (root / name).is_file()]
    for folder, pattern in DOC_FOLDERS:
        files.extend(sorted((root / folder).glob(pattern)))
    return files


def _script_tokens(text):
    for token in re.findall(r'`([^`\n]+)`', text):
        path = token.replace('\\', '/').strip()
        if not path.startswith('scripts/') or not path.endswith('.py'):
            continue
        if any(mark in path for mark in '<>*%'):
            continue
        yield path


def _missing_scripts(root, files):
    root = Path(root)
    missing = []
    for file in files:
        for path in _script_tokens(_read(file)):
            if not (root / path).is_file():
                missing.append(f'{file.relative_to(root).as_posix()}: {path}')
    return missing


def test_1_absent_docs_and_no_run_log_reference():
    """run-log/commercial-pack/metrics-hypotheses docs are gone and no tracked
    .md still names run-log.md (docs/factory-v1/STATE.md does today)."""
    for name in ABSENT_DOCS:
        assert not (ROOT / name).exists(), f'{name} must be absent'
    hits = []
    for file in sorted(ROOT.rglob('*.md')):
        parts = file.relative_to(ROOT).parts
        if parts[0] in ('.git', 'runs'):
            continue
        if 'run-log.md' in _read(file):
            hits.append(file.relative_to(ROOT).as_posix())
    assert not hits, 'run-log.md still referenced: ' + ', '.join(hits)


def test_2_docs_referenced_scripts_exist():
    """Every backticked scripts/<name>.py in the docs exists.

    GREEN on base 0b9853e; RED on the Phase 6 base (after the Phase 5
    deletions) until README/stations/demo-script/run-ledger stop naming the
    deleted scripts."""
    files = _doc_files(ROOT)
    assert len(files) >= 10, f'only {len(files)} docs scanned'
    missing = _missing_scripts(ROOT, files)
    assert not missing, 'docs name missing scripts: ' + ', '.join(missing)


def _contract_rows():
    rows = {}
    for line in _read(ROOT / 'docs/plugin-contract.md').splitlines():
        if not line.startswith('| `'):
            continue
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if len(cells) < 3:
            continue
        command = cells[0].strip('`')
        if not re.fullmatch(r'[a-z_]+', command):
            continue
        rows[command] = {'script': cells[1].strip('`'), 'cli': cells[2]}
    return rows


def test_3_contract_matches_manifest():
    """The contract table and factory.plugin.json entrypoints agree, and the
    board row documents the report/accept/approve verbs (missing today)."""
    entrypoints = json.loads(_read(ROOT / 'factory.plugin.json'))['entrypoints']
    rows = _contract_rows()
    assert set(rows) == set(entrypoints), (
        f'contract {sorted(rows)} != manifest {sorted(entrypoints)}')
    for command, path in entrypoints.items():
        assert rows[command]['script'] == path, command
    board_cli = rows['board']['cli']
    for verb in ('report', 'accept', 'approve'):
        assert verb in board_cli, f'board CLI cell missing {verb!r}: {board_cli}'


def test_4_trust_documents_completed_scripts():
    """TRUST.md tells the owner what usage_picture.py and supervision_watch.py
    read and write (both shipped, neither documented today)."""
    text = _read(ROOT / 'TRUST.md')
    for path in ('scripts/usage_picture.py', 'scripts/supervision_watch.py'):
        assert path in text, f'TRUST.md missing {path}'


def test_5_run_ledger_shrunk():
    """docs/run-ledger.md is a short pointer to the board report and
    events.jsonl, not the 138-line script manual it is today."""
    text = _read(ROOT / 'docs/run-ledger.md')
    lines = len(text.splitlines())
    assert lines <= 40, f'docs/run-ledger.md is {lines} lines'
    assert 'board.py report' in text
    assert 'events.jsonl' in text


def test_6_pi_templates():
    """plan-mode-fable.md is back under its old name at <=45 lines, and
    ticket-split-astra.md is a short prompt that points at the templates
    instead of duplicating the ticket skeleton."""
    fable = ROOT / 'optional/pi/templates/plan-mode-fable.md'
    assert fable.is_file(), 'plan-mode-fable.md must exist under its old name'
    lines = len(_read(fable).splitlines())
    assert lines <= 45, f'plan-mode-fable.md is {lines} lines'
    astra = ROOT / 'optional/pi/templates/ticket-split-astra.md'
    assert astra.is_file(), 'ticket-split-astra.md must stay'
    text = _read(astra)
    lines = len(text.splitlines())
    assert lines <= 45, f'ticket-split-astra.md is {lines} lines'
    assert 'templates/ticket.md' in text
    assert 'templates/PLAN.md' in text
    assert not SKELETON_LINE.search(text), (
        'ticket-split-astra.md still carries a duplicate ticket skeleton '
        '(May touch: line)')


def test_7_templates_goal_single_and_no_bom():
    """templates/PLAN.md states the WP Goal line once (duplicated today) and
    templates/ticket.md carries no UTF-8 BOM (it does today)."""
    plan = _read(ROOT / 'templates/PLAN.md')
    goals = [line for line in plan.splitlines()
             if line.startswith('Goal: <enduring')]
    assert len(goals) == 1, f'{len(goals)} Goal: <enduring...> lines in PLAN.md'
    data = (ROOT / 'templates/ticket.md').read_bytes()
    assert not data.startswith(b'\xef\xbb\xbf'), 'templates/ticket.md has a UTF-8 BOM'


def test_8_cold_owner_kit_proof_copy_synced():
    """The kit keeps its standalone proof_check.py (PARKED.md: so the kit works
    outside this repo) and the copy matches scripts/proof_check.py byte for
    byte (hashes differ today)."""
    source = ROOT / 'scripts/proof_check.py'
    copy = ROOT / 'cold-owner-kit/proof_check.py'
    assert copy.is_file(), 'standalone kit copy deleted; the kit must work outside the repo'
    parked = _read(ROOT / 'cold-owner-kit/PARKED.md')
    assert 'proof_check.py' in parked
    assert 'standalone' in parked.lower()
    source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    copy_sha = hashlib.sha256(copy.read_bytes()).hexdigest()
    assert source_sha == copy_sha, (
        f'cold-owner-kit copy drifted: {source_sha[:12]} != {copy_sha[:12]}')


def test_9_clean_clone_journey(tmp_path):
    """A clean clone (git-tracked files only) runs `setup.py --core` green and
    its docs name no missing script."""
    if os.environ.get('MUSE_FACTORY_P6_CLONE'):
        # setup.py inside the clone runs this suite again; stop the recursion.
        return
    clone = tmp_path / 'clone'
    clone.mkdir()
    listing = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT,
                             capture_output=True, timeout=120)
    assert listing.returncode == 0, listing.stderr
    for name in listing.stdout.decode('utf-8').split('\0'):
        if not name or name.startswith('runs/'):
            continue
        target = clone / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    # setup.py requires a git clone; an empty fresh repo is enough.
    subprocess.run(['git', 'init', '-q'], cwd=clone, check=True,
                   capture_output=True, timeout=120)
    proc = subprocess.run(
        [sys.executable, 'scripts/setup.py', '--core'], cwd=clone,
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        env=dict(os.environ, MUSE_FACTORY_P6_CLONE='1'), timeout=900)
    assert proc.returncode == 0, 'setup.py --core in clean clone:\n' + (
        proc.stdout + proc.stderr)[-3000:]
    missing = _missing_scripts(clone, _doc_files(clone))
    assert not missing, 'clone docs name missing scripts: ' + ', '.join(missing)
