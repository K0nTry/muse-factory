"""Phase 1 bypass tests — the adversarial contract for mechanical proof.

FROZEN for Phase 1 builders — do not edit.

One test per bypass row (B1-B9) plus the three doc-consistency findings
(F4-F6). Every test here FAILS on the base commit ca25ba1 because the bypass
SUCCEEDS today (or, for B7/B8, because scripts/store.py does not exist yet —
the failure message says so), and every test must PASS on head after the
Phase 1 fixes. If a builder cannot make a test pass as written, the contract
is renegotiated with the judge node (1A), not edited here.

Contract points these tests demand (CLI level, from the Phase 1 mission):

- scripts/store.py (new): `append(jobdir, event_dict)` writes one JSON line to
  <jobdir>/events.jsonl under a per-job lock; each line carries the hash of
  the previous line. `verify(jobdir)` returns True when the log is absent or
  empty or every line is valid JSON with an intact chain, and False otherwise
  (it never raises on content problems). Writes are atomic (os.replace): an
  interrupted write leaves the old file or the new file, never half.
- scripts/board.py: `accept <job> <WP>` is the only path to DONE;
  `transition ... DONE` and a `VERIFIED:` line no longer produce DONE;
  `reconcile --close-check` re-verifies refs/hashes and re-runs every Gate.
- scripts/return_check.py: a Gate block needs exactly one `exit=` and it must
  be 0 (`PASS ... exit=1` is REJECT); a changed Rules section is REJECT;
  `gsd=lite` is REJECT in a builder lane; a degenerate Identity
  (base == head, e.g. `base=HEAD head=HEAD`) is REJECT.
- scripts/gate.py: a missing or empty command exits 2 (usage), not 0 or 1.
"""
import importlib.util
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'scripts' / 'board.py'
GATE = ROOT / 'scripts' / 'gate.py'
RETURN_CHECK = ROOT / 'scripts' / 'return_check.py'
SCRIPTS = ROOT / 'scripts'
IDENTITY = ['-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgsign=false']
GATE_CMD = 'python -m pytest -q tests/test_value.py'

_RULES_SRC = (ROOT / 'templates' / 'ticket.md').read_text(encoding='utf-8')
_CANONICAL_RULES = _RULES_SRC[_RULES_SRC.index('\nRules:') + 1:].splitlines()


def _run(script, *args, cwd=None, timeout=90):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          cwd=cwd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout)


def _git(repo, *args):
    proc = subprocess.run(['git', *IDENTITY, *args], cwd=repo, capture_output=True,
                          text=True, encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _ticket(job, wp='WP-01', may=('impl.py',), gate=GATE_CMD, rules=None,
            goal='impl.py exposes VALUE 2'):
    """A LINTED builder-lane ticket with the canonical Rules block."""
    tdir = job / 'tickets'
    tdir.mkdir(parents=True, exist_ok=True)
    lines = [f'# {wp}: title', f'Goal: {goal}', 'Milestone: M1', 'Difficulty: S',
             'Harness: opencode', 'Lane: builder',
             'Model: opencode/muse-ember-1.1-free', 'Effort: max', 'Paid: no',
             'Approval: not-required', 'Depends on: none', 'May touch:']
    lines += [f'- {p}' for p in may]
    lines += ['Tasks:', '1. do it', 'Checks:', '- C-01: impl.VALUE == 2',
              f'Gate: {gate}']
    lines += rules if rules is not None else _CANONICAL_RULES
    (tdir / f'{wp}.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _init(job):
    proc = _run(BOARD, 'init', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _rows(job):
    out = {}
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) == 10 and cells[0].startswith('WP-'):
            out[cells[0]] = cells
    return out


def _set_cell(job, wp, idx, value):
    path = job / 'BOARD.md'
    lines = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith(f'| {wp} |'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            cells[idx] = value
            line = '| ' + ' | '.join(cells) + ' |'
        lines.append(line)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _return_text(skills='unlazy=loaded ponytail=lite gsd=core:gsd-fast',
                 identity='branch=work/wp-01 base=' + 'a' * 40 + ' head=' + 'b' * 40,
                 gate_lines=('exit=0', '1 passed in 0.10s'),
                 check_line='- C-01: PASS ' + GATE_CMD + ' exit=0',
                 files=('impl.py',)):
    lines = ['# Return WP-01', 'STATUS: PASS', 'Attempt: 1 of 2',
             f'Identity: {identity}', f'Skills: {skills}', 'Commits:',
             f"- {'b' * 40} set VALUE to 2", f'Gate: {GATE_CMD}',
             *gate_lines, 'Checks:', check_line, 'Files:',
             *[f'- {f}' for f in files], 'UNCHECKED: none',
             'Notes: gate red on base, green on head.']
    return '\n'.join(lines) + '\n'


def _mini_repo(tmp_path, name='repo'):
    """base commit, then a head commit touching impl.py AND foreign.py."""
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'impl.py').write_text('VALUE = 1\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    base = _git(repo, 'rev-parse', 'HEAD')
    (repo / 'impl.py').write_text('VALUE = 2\n', encoding='utf-8')
    (repo / 'foreign.py').write_text('FOREIGN = 1\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'head')
    head = _git(repo, 'rev-parse', 'HEAD')
    return repo, base, head


def _import_store():
    """Load scripts/store.py; on base it does not exist — say so honestly."""
    path = SCRIPTS / 'store.py'
    if not path.exists():
        pytest.fail('mechanism missing on base: scripts/store.py (the locked, '
                    'hash-chained, append-only events.jsonl with atomic writes) '
                    'does not exist yet — Phase 1 builders add it; without it '
                    'there is no lock/atomicity mechanism to test (B7/B8).')
    spec = importlib.util.spec_from_file_location('store', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- bypass rows

def test_b1_verified_line_without_work_does_not_close(tmp_path):
    """B1: one `VERIFIED: WP-01` line and no work files must not close."""
    job = tmp_path / 'job'
    _ticket(job)
    _init(job)
    (job / 'STATE.md').write_text('VERIFIED: WP-01\n', encoding='utf-8')
    proc = _run(BOARD, 'reconcile', job, '--close-check', cwd=tmp_path)
    assert proc.returncode == 1, (
        f'B1 bypass succeeds today: a single VERIFIED line with no work files '
        f'closes the board (close-check exit {proc.returncode})')
    assert 'Traceback' not in proc.stderr
    assert _rows(job)['WP-01'][1] != 'DONE'


def test_b2_manual_transition_done_refused(tmp_path):
    """B2: a manual `transition ... DONE` must be refused, not accepted."""
    job = tmp_path / 'job'
    _ticket(job)
    _init(job)
    _set_cell(job, 'WP-01', 1, 'VERIFY')
    proc = _run(BOARD, 'transition', job, 'WP-01', 'DONE', cwd=tmp_path)
    assert proc.returncode != 0, (
        'B2 bypass succeeds today: manual VERIFY->DONE transition accepted')
    assert _rows(job)['WP-01'][1] != 'DONE'


def test_b3_gate_exit_lines_and_pass_exit_one_rejected(tmp_path):
    """B3: Gate blocks with exit=1 plus exit=0, and PASS ... exit=1 checks."""
    job = tmp_path / 'job'
    _ticket(job)
    ticket = job / 'tickets' / 'WP-01.md'
    # (a) Gate block carrying a failing run and a passing run at once.
    ret_a = tmp_path / 'ret_a.md'
    ret_a.write_text(_return_text(gate_lines=('exit=1', '3 failed in 1.20s',
                                               'exit=0', '1 passed in 0.30s')),
                     encoding='utf-8')
    proc = _run(RETURN_CHECK, ticket, ret_a)
    assert proc.returncode == 1 and proc.stdout.startswith('REJECT'), (
        f'B3a bypass succeeds today: Gate block with exit=1 and exit=0 '
        f'accepted: {proc.stdout}')
    # (b) A Check reported PASS while its command exited 1.
    ret_b = tmp_path / 'ret_b.md'
    ret_b.write_text(_return_text(check_line='- C-01: PASS ' + GATE_CMD +
                                  ' exit=1'), encoding='utf-8')
    proc = _run(RETURN_CHECK, ticket, ret_b)
    assert proc.returncode == 1 and proc.stdout.startswith('REJECT'), (
        f'B3b bypass succeeds today: Check PASS with exit=1 accepted: '
        f'{proc.stdout}')


def test_b4_degenerate_identity_with_foreign_change_rejected(tmp_path):
    """B4: `base=HEAD head=HEAD` while a foreign file changed must REJECT.

    The repo carries a foreign change (foreign.py, outside May touch) under a
    degenerate Identity. Without --repo, return_check cannot see the repo, so
    the degenerate Identity is the only handle — and it must be rejected on
    its face (base == head can never prove a change)."""
    _mini_repo(tmp_path)
    job = tmp_path / 'job'
    _ticket(job)
    ret = tmp_path / 'ret.md'
    ret.write_text(_return_text(identity='branch=main base=HEAD head=HEAD'),
                   encoding='utf-8')
    proc = _run(RETURN_CHECK, job / 'tickets' / 'WP-01.md', ret)
    assert proc.returncode == 1 and proc.stdout.startswith('REJECT'), (
        f'B4 bypass succeeds today: degenerate Identity base=HEAD head=HEAD '
        f'accepted: {proc.stdout}')


def test_b5_rules_dot_and_gsd_lite_rejected(tmp_path):
    """B5: one extra dot in Rules + gsd=lite in a builder lane must REJECT."""
    job = tmp_path / 'job'
    rules = [l + ('.' if l.startswith('Load skills:') else '')
             for l in _CANONICAL_RULES]
    _ticket(job, rules=rules)
    ret = tmp_path / 'ret.md'
    ret.write_text(_return_text(skills='unlazy=loaded ponytail=lite gsd=lite'),
                   encoding='utf-8')
    proc = _run(RETURN_CHECK, job / 'tickets' / 'WP-01.md', ret)
    assert proc.returncode == 1 and proc.stdout.startswith('REJECT'), (
        f'B5 bypass succeeds today: changed Rules + gsd=lite accepted: '
        f'{proc.stdout}')


def test_b6_gate_empty_or_missing_command_exits_2(tmp_path):
    """B6: gate.py with no command, or `-- ""`, must exit 2 (usage)."""
    proc = _run(GATE)  # no command at all: today an empty shell command runs
    assert proc.returncode == 2, (
        f'B6a bypass succeeds today: bare gate.py exits {proc.returncode} '
        f'(empty command treated as success)')
    repo, base, head = _mini_repo(tmp_path)
    # cwd=repo: the refs are real there, so today's failure mode is the empty
    # command being RUN as a command (NOT RED ON BASE, exit 1) — not a git crash.
    proc = _run(GATE, '--red-green', base, head, '--', '', cwd=repo)
    assert proc.returncode == 2, (
        f'B6b bypass succeeds today: --red-green with an empty command exits '
        f'{proc.returncode} (it is run as a command, not refused as usage): '
        f'{proc.stdout.strip()!r}')


def test_b7_twenty_concurrent_appends_all_survive(tmp_path):
    """B7: 20 concurrent appends across 20 packages must all survive."""
    store = _import_store()
    job = tmp_path / 'job'
    job.mkdir()
    wps = [f'WP-{i:02d}' for i in range(1, 21)]
    code_tmpl = ("import sys; sys.path.insert(0, {scripts!r}); import store; "
                 "store.append({job!r}, {{'wp': {wp!r}, 'n': {n}}})")
    procs = [subprocess.Popen(
        [sys.executable, '-c',
         code_tmpl.format(scripts=str(SCRIPTS), job=str(job), wp=wp, n=i)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for i, wp in enumerate(wps)]
    for p, wp in zip(procs, wps):
        _out, err = p.communicate(timeout=90)
        assert p.returncode == 0, f'{wp} append failed: {err.decode("utf-8", "replace")}'
    assert store.verify(job) is True, 'hash chain broken after 20 concurrent appends'
    events = [json.loads(line)
              for line in (job / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(events) == 20, f'changes lost: only {len(events)}/20 events survived'
    assert sorted(e['wp'] for e in events) == sorted(wps)
    # The chain is real: tampering with one line must fail verify.
    lines = (job / 'events.jsonl').read_text(encoding='utf-8').splitlines()
    mid = lines[10]
    lines[10] = mid[:-1] + ('A' if mid[-1] != 'A' else 'B')
    (job / 'events.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    assert store.verify(job) is False, 'verify did not catch a tampered line'


def test_b8_interrupted_write_never_leaves_half_file(tmp_path):
    """B8: an interrupted write leaves the old file or the new file, never half."""
    store = _import_store()
    random.seed(20261220)
    observed = 0
    for attempt in range(6):
        job = tmp_path / f'job{attempt}'
        job.mkdir()
        code = ("import sys; sys.path.insert(0, {scripts!r}); import store; "
                "for i in range(15): store.append({job!r}, "
                "{{'n': i, 'blob': 'x' * 65536}})")
        proc = subprocess.Popen(
            [sys.executable, '-c', code.format(scripts=str(SCRIPTS), job=str(job))],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        # Kill mid-sequence: wait (bounded) for the first event to land.
        deadline = time.time() + 15
        while not (job / 'events.jsonl').exists() and time.time() < deadline:
            time.sleep(0.01)
        time.sleep(random.uniform(0.0, 0.05))
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        proc.stderr.read()
        proc.stderr.close()
        ev = job / 'events.jsonl'
        if ev.exists():
            text = ev.read_text(encoding='utf-8', errors='replace')
            lines = [l for l in text.splitlines() if l.strip()]
            for line in lines:
                try:
                    json.loads(line)
                except json.JSONDecodeError:
                    pytest.fail(f'B8 half-file on attempt {attempt}: '
                                f'events.jsonl ends mid-line (truncated JSON): '
                                f'{line[-60:]!r}')
            assert store.verify(job) is True, (
                f'B8 half-file on attempt {attempt}: interrupted write left a '
                f'broken (half) log')
            observed += 1
    assert observed > 0, ('no writer was ever observed with events on disk; '
                          'the test was vacuous')


def test_b9_forged_accepted_event_not_trusted(tmp_path):
    """B9: a hand-forged `accepted` event with no real work must not close."""
    job = tmp_path / 'job'
    _ticket(job)
    _init(job)
    (job / 'STATE.md').write_text('VERIFIED: WP-01\n', encoding='utf-8')
    forged = {'type': 'accepted', 'wp': 'WP-01',
              'repo': str(tmp_path / 'nowhere'), 'branch': 'main',
              'base': '0' * 40, 'head': '1' * 40, 'gate': 'exit=0'}
    (job / 'events.jsonl').write_text(json.dumps(forged) + '\n', encoding='utf-8')
    proc = _run(BOARD, 'reconcile', job, '--close-check', cwd=tmp_path)
    assert proc.returncode == 1, (
        f'B9 bypass succeeds today: a forged accepted event with no real work '
        f'still closes the board (close-check exit {proc.returncode})')
    assert 'Traceback' not in proc.stderr
    assert _rows(job)['WP-01'][1] != 'DONE'


# ------------------------------------------------------------ doc consistency

def test_f4_readme_ci_claim_matches_workflow_matrix():
    """F4: every numeric CI-green claim in the README must equal the real
    workflow-matrix combo count (os list x python list - excludes).

    Structural, not phrasing-bound: a README that states no numeric claim
    makes no numeric claim to contradict (the base lie is `6/6 green` while
    ci.yml runs 5 combos — macos-latest x 3.9 is excluded); any claim, now
    or later, must match the matrix in either direction."""
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    claims = re.findall(r'(\d+)\s*/\s*(\d+)\s+green', readme)
    ci = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    os_m = re.search(r'os:\s*\[([^\]]+)\]', ci)
    py_m = re.search(r'python:\s*\[([^\]]+)\]', ci)
    assert os_m and py_m, 'could not parse the CI matrix from .github/workflows/ci.yml'
    n_os = len([x for x in os_m.group(1).split(',') if x.strip()])
    n_py = len([x for x in py_m.group(1).split(',') if x.strip()])
    excluded = len(re.findall(r'-\s*os:\s*\S+\s*\n\s*python:\s*[\'\"]?\S+[\'\"]?', ci))
    actual = n_os * n_py - excluded
    for claimed, total in claims:
        assert claimed == total == str(actual), (
            f'README claims {claimed}/{total} green CI combos, but the workflow '
            f'matrix has {actual} (os={n_os} x python={n_py} - {excluded} excluded)')


def test_f5_board_template_attempt_cap_matches_code():
    """F5: the template attempt cap must equal the cap the code enforces."""
    board_src = (ROOT / 'scripts' / 'board.py').read_text(encoding='utf-8')
    pre_src = (ROOT / 'scripts' / 'predispatch.py').read_text(encoding='utf-8')
    board_m = re.search(r"attempt'\]\s*>=\s*(\d+)", board_src)
    pre_m = re.search(r"'max_attempts':\s*(\d+)", pre_src)
    assert board_m and pre_m, 'could not find the attempt cap in the code'
    assert board_m.group(1) == pre_m.group(1), 'code caps disagree (board vs predispatch)'
    code_cap = board_m.group(1)
    tmpl = (ROOT / 'templates' / 'BOARD.md').read_text(encoding='utf-8')
    doc_caps = ([int(x) for x in re.findall(r'cap\s+(\d+)', tmpl)] +
                [int(x) for x in re.findall(r'Attempt\s*<\s*(\d+)', tmpl)])
    assert doc_caps, 'templates/BOARD.md no longer states an attempt cap'
    assert set(doc_caps) == {int(code_cap)}, (
        f'template says cap {sorted(set(doc_caps))}, code enforces {code_cap}')


def test_f6_contract_table_matches_manifest_entrypoints():
    """F6: the contract command table must list exactly the manifest entrypoints."""
    contract = (ROOT / 'docs' / 'plugin-contract.md').read_text(encoding='utf-8')
    doc_cmds = re.findall(r'^\|\s*`([^`]+)`\s*\|', contract, re.M)
    manifest = json.loads((ROOT / 'factory.plugin.json').read_text(encoding='utf-8'))
    entrypoints = set(manifest['entrypoints'])
    assert doc_cmds, 'no command-table rows found in docs/plugin-contract.md'
    assert set(doc_cmds) == entrypoints, (
        f'contract lists {sorted(set(doc_cmds))}, manifest entrypoints are '
        f'{sorted(entrypoints)}')