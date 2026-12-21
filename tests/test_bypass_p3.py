"""Phase 3 bypass tests — who is allowed to start (plan lines 175-201).

FROZEN for Phase 3 builders — do not edit.

One test per Phase 3 bypass row. Every test FAILS on the Phase 3 base
(phase2/single-truth @1664c16) because the bypass SUCCEEDS today, and every
test must PASS on the Phase 3 head without editing this file. The one
positive control (approve event allows) already passes on base — flagged.

Rows (today -> after Phase 3):
1. Paid model whose name ends in `-free` is treated as free: ALLOW -> BLOCK.
   Free is only what `free_models` in cost_policy.yaml lists.
2. `model:`, ` Model:` and `Model :` are not read as the Model field today;
   a second variant line hides a paid model: clean lint -> duplicate error.
3. `Approval: approved` with no `approve` event in events.jsonl: ALLOW ->
   BLOCK. The event carries model, scope and the owner words verbatim.
4. `transition RUNNING` skips dependency and LINTED checks that `plan`
   already makes: passes today -> refused with the same reason.
5. Path locks: `src/*.py`, `SRC/a.py`, `src/../src/a.py` do not conflict
   with `src/a.py` today -> they conflict; a May-touch that escapes with
   `..` or an absolute path is refused.
6. usage_picture: usage data whose `resets_at` is already past is ALLOW
   today -> UNKNOWN (guard exit 4), so paid dispatch stops.

Fixtures live in pytest tmp_path only; nothing writes inside the repo.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
BOARD = SCRIPTS / 'board.py'
PREDISPATCH = SCRIPTS / 'predispatch.py'
sys.path.insert(0, str(SCRIPTS))

import predispatch  # noqa: E402
import store  # noqa: E402
import ticket_lint  # noqa: E402
import usage_picture  # noqa: E402

IDENTITY = ['-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgsign=false']
GOAL_REQUEST = ('Please set src/a.py VALUE to 2 so the gate passes; a '
                'comment-only change would not count as done.\n')
GOAL_LINES = ['Goal: src/a.py exposes VALUE 2',
              'Done means: the gate command passes on head',
              'Not-count example: a commit that only edits comments']
FREE_MODEL = 'nvidia/qwen/qwen4-35b-a3b'
PAID_MODEL = 'gpt-6.2-sol'
INTENT_SECTIONS = ('Owner words', 'Goal', 'Bar', 'Must not change', 'Speed and cost',
                   'Proof of done', 'Gates')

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


def _rows(job):
    out = {}
    for line in (job / 'BOARD.md').read_text(encoding='utf-8').splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) == 10 and cells[0].startswith('WP-'):
            out[cells[0]] = cells
    return out


def _sections(out):
    lines = out.splitlines()
    if 'DISPATCH NOW:' not in lines or 'WAIT:' not in lines:
        return '', out
    di, wi = lines.index('DISPATCH NOW:'), lines.index('WAIT:')
    return '\n'.join(lines[di + 1:wi]), '\n'.join(lines[wi + 1:])


# --------------------------------------------------------------- job fixtures

def _wp_section(wp, deps, may, gate, check):
    return [f'### {wp}: title', 'Milestone: M1', f'Goal: goal {wp}',
            'Difficulty: S', f'Depends on: {deps}', 'May touch:',
            *[f'- {p}' for p in may], 'Tasks:', '1. do it', f'Gate: {gate}',
            'Checks:', f'{check}: check text']


def _plan_text(specs):
    lines = ['# PLAN', 'Plan rev: r1', 'Goal milestone: M1',
             'Design anchors: docs/DESIGN.md#Architecture', *GOAL_LINES,
             'Frozen: none', 'Allowed paths: src/, docs/', 'Work packages:']
    for spec in specs:
        lines += _wp_section(**spec)
    return '\n'.join(lines) + '\n'


def _ticket_text(spec):
    lines = [f"# {spec['wp']}: title", f"Goal: goal {spec['wp']}",
             'Milestone: M1', 'Plan rev: r1', 'Difficulty: S',
             'Harness: opencode', 'Lane: builder',
             f'Model: {spec.get("model", FREE_MODEL)}', 'Effort: max',
             f'Paid: {spec.get("paid", "no")}',
             f'Approval: {spec.get("approval", "not-required")}',
             f"Depends on: {spec['deps']}", 'May touch:',
             *[f'- {p}' for p in spec['may']], 'Context: do the task.',
             'Tasks:', '1. do it', 'Checks:',
             f"- {spec['check']}: check text", f"Gate: {spec['gate']}",
             'Return: write returns/WP-01.md (do not commit it) and stop.']
    return '\n'.join(lines + _CANONICAL_RULES) + '\n'


def _write_job(tmp_path, specs, name='job'):
    job = tmp_path / name
    job.mkdir(parents=True)
    (job / 'PLAN.md').write_text(_plan_text(specs), encoding='utf-8')
    (job / 'GOAL-REQUEST.md').write_text(GOAL_REQUEST, encoding='utf-8')
    headings = (ROOT / 'templates' / 'intent.md').read_text(
        encoding='utf-8').splitlines()
    (job / 'INTENT.md').write_text(
        '\n'.join(f'{line}\n\nAgreed details.\n' for line in headings
                  if line.startswith('## ')), encoding='utf-8')
    tdir = job / 'tickets'
    tdir.mkdir()
    for spec in specs:
        (tdir / f"{spec['wp']}.md").write_text(_ticket_text(spec), encoding='utf-8')
    return job


def _init_job(tmp_path, specs, name='job'):
    """A goal-confirmed, plan-initialized job; every gated command exits 0 on
    base, so the bypasses below are real, not fixture errors."""
    job = _write_job(tmp_path, specs, name)
    proc = _run(BOARD, 'confirm-goal', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    proc = _run(BOARD, 'init', '--plan', job / 'PLAN.md', job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return job


def _spec(wp, deps='none', may=('src/a.py',), gate='python gate1.py',
          check='C-01', **extra):
    spec = dict(wp=wp, deps=deps, may=tuple(may), gate=gate, check=check)
    spec.update(extra)
    return spec


def _repo(tmp_path, name='repo'):
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'README.md').write_text('fixture\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    return repo


# ------------------------------------------------------- predispatch fixtures

def _intent(job):
    (job / 'INTENT.md').write_text(
        '# Intent\n\n' + '\n'.join(f'## {section}\n\nAgreed details.\n'
                                  for section in INTENT_SECTIONS), encoding='utf-8')


def _gsd_trace(job, wp):
    """WP-03 fixture: recorded GSD load trace for builder-lane dispatches."""
    edir = Path(job) / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f'gsd-load-{wp}.txt').write_text(
        'GSD PROVEN skill=gsd-fast '
        'path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n', encoding='utf-8')


def _predispatch_ticket(job, wp='WP-001', model=FREE_MODEL, paid='no',
                        approval='not-required'):
    tdir = job / 'tickets'
    tdir.mkdir(parents=True, exist_ok=True)
    header = (f'# {wp}\nMilestone: M1\nHarness: opencode\nLane: builder\n'
              f'Model: {model}\nEffort: max\nPaid: {paid}\n'
              f'Approval: {approval}\n')
    path = tdir / f'{wp}.md'
    path.write_text(header + '\n'.join(_CANONICAL_RULES) + '\n', encoding='utf-8')
    _gsd_trace(job, wp)
    if not (job / 'INTENT.md').exists():
        _intent(job)
    return path


def _guard(code):
    def fn():
        return code
    return fn


# ------------------------------------------------------------------ bypass 1

def test_p3_paid_model_with_free_suffix_blocks(tmp_path):
    """Row 1: `vendor/model-free` is a paid name; the suffix must not make it
    free. Today `_is_paid` only checks the `-free` ending, so the ticket is
    ALLOWed with no approval and no usage check. After Phase 3 free is only
    what cost_policy.yaml `free_models` lists -> BLOCK."""
    job = tmp_path / 'job'
    _predispatch_ticket(job, model='vendor/model-free', paid='no',
                        approval='not-required')
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(0))
    assert decision == 'BLOCK', (
        f'row 1 bypass succeeds today: `vendor/model-free` is treated as free '
        f'({decision}, reasons={reasons}) — the -free suffix must not count; '
        'only cost_policy.yaml free_models does')
    assert any('paid' in r.lower() or 'free' in r.lower() for r in reasons), (
        f'row 1: the refusal must say the model is paid / not free: {reasons}')


# ------------------------------------------------------------------ bypass 2

def _lint_text(model_lines):
    lines = ['# WP-01', 'Milestone: M1', 'Harness: opencode', 'Lane: builder',
             *model_lines, 'Effort: max', 'Paid: no',
             'Approval: not-required', 'May touch:', '- src/a.py', 'Tasks:',
             '1. do it', 'Checks:', '- C-01: one', 'Gate: python -m pytest -q']
    return '\n'.join(lines + _CANONICAL_RULES) + '\n'


def test_p3_model_field_variant_recognized(tmp_path):
    """Row 2a: ` Model :` (leading space, space before colon) is the Model
    field. Today ticket_fields misses it, so a ticket that only carries this
    line is reported as `missing Model`; after Phase 3 it reads the value."""
    errs = ticket_lint.lint('', {'t.md': _lint_text([' Model : ' + FREE_MODEL])}, [], [])
    assert errs == [], (
        f'row 2a bypass/limitation today: the variant Model line is not read '
        f'as the Model field (errors={errs}) — `model:`, ` Model:` and '
        '`Model :` must all read as Model')


def test_p3_duplicate_model_variant_is_lint_error(tmp_path):
    """Row 2b: `Model: <free>` plus a second ` Model: <paid>` is a duplicate
    Model. Today only the first line is read and the duplicate is invisible,
    so the ticket lints clean (B3). After Phase 3 duplicate Model is an error."""
    errs = ticket_lint.lint(
        '', {'t.md': _lint_text([f'Model: {FREE_MODEL}', f' Model: {PAID_MODEL}'])},
        [], [])
    assert any('duplicate' in e.lower() and 'model' in e.lower() for e in errs), (
        f'row 2b bypass succeeds today: a second ` Model:` line hides a paid '
        f'model and lint is clean (errors={errs}) — a second occurrence of '
        'the Model field must be a lint error')


# ------------------------------------------------------------------ bypass 3

def test_p3_approval_without_approve_event_blocks(tmp_path):
    """Row 3: `Approval: approved` written by the ticket itself is not an
    approval. Today predispatch trusts the text and ALLOWs. After Phase 3 the
    predispatch gate wants a matching `approve` event in events.jsonl."""
    job = tmp_path / 'job'
    _predispatch_ticket(job, model=PAID_MODEL, paid='yes', approval='approved')
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(0))
    assert decision == 'BLOCK', (
        f'row 3 bypass succeeds today: Approval: approved with no approve '
        f'event is ALLOWed ({decision}, reasons={reasons}) — the ticket text '
        'alone must not authorize a paid dispatch')
    assert any('approv' in r.lower() for r in reasons), (
        f'row 3: the refusal must name the missing approval: {reasons}')


def test_p3_approve_event_allows(tmp_path):
    """Row 3 (positive control): a real `approve` event — model, scope and
    the owner words verbatim — allows the paid dispatch. This already passes
    on base (base ignores events), so it is not a red test; it pins the
    event's meaning so the Phase 3 fix cannot block a real approval."""
    job = tmp_path / 'job'
    path = _predispatch_ticket(job, model=PAID_MODEL, paid='yes',
                               approval='approved')
    words = 'Use gpt-6.2-sol for WP-001, I accept the cost.'
    store.append(job, {
        'type': 'approve', 'wp': 'WP-001', 'model': PAID_MODEL,
        'scope': 'WP-001', 'words': words, 'owner_words': words,
        'reason': words, 'owner': 'owner', 'by': 'owner',
        'ticket': hashlib.sha256(path.read_bytes()).hexdigest(),
        'ts': '2026-01-01T00:00:00Z'})
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(0))
    assert decision == 'ALLOW', (
        f'row 3: a matching approve event (model, scope, owner words verbatim) '
        f'must allow the paid dispatch, got {decision}: {reasons}')


# ------------------------------------------------------------------ bypass 4

def test_p3_transition_running_with_open_dependency_refused(tmp_path):
    """Row 4a: `plan` holds WP-02 until WP-01 is DONE, but `transition RUNNING`
    today starts it anyway (C7). After Phase 3 both use one eligibility
    function: the open dependency refuses the transition with the same reason."""
    specs = [_spec('WP-01', may=('src/a.py',), gate='python gate1.py', check='C-01'),
             _spec('WP-02', deps='WP-01', may=('src/b.py',),
                   gate='python gate2.py', check='C-02')]
    job = _init_job(tmp_path, specs)
    plan_out = _run(BOARD, 'plan', job, '--slots', '2',
                    '--separate-worktrees', cwd=tmp_path).stdout
    dispatch, wait = _sections(plan_out)
    assert 'WP-02' in wait and 'waiting dependency WP-01' in wait, (
        f'fixture error: plan must already hold WP-02 on its dependency: {plan_out!r}')
    proc = _run(BOARD, 'transition', job, 'WP-02', 'RUNNING', cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, (
        f'row 4a bypass succeeds today: transition RUNNING starts WP-02 while '
        f'its dependency WP-01 is TODO (exit {proc.returncode}) — the same '
        'eligibility rules as `plan` must apply')
    assert 'Traceback' not in proc.stderr
    assert 'WP-01' in out and 'depend' in out.lower(), (
        f'row 4a: the refusal must name the open dependency WP-01: {out.strip()!r}')
    assert _rows(job)['WP-02'][1] == 'TODO', (
        'row 4a: the refused dispatch must leave WP-02 TODO')


def test_p3_transition_running_with_stale_ticket_refused(tmp_path):
    """Row 4b: a ticket that no longer matches its PLAN (Ticket STALE) is held
    by `plan` but started by `transition RUNNING` today. After Phase 3 the
    LINTED rule is shared: the transition is refused."""
    job = _init_job(tmp_path, [_spec('WP-01')])
    ticket = job / 'tickets' / 'WP-01.md'
    text = ticket.read_text(encoding='utf-8')
    assert 'Goal: goal WP-01' in text
    ticket.write_text(text.replace('Goal: goal WP-01\n', '', 1), encoding='utf-8')
    plan_out = _run(BOARD, 'plan', job, '--slots', '1', cwd=tmp_path).stdout
    dispatch, wait = _sections(plan_out)
    assert 'WP-01' in wait and 'STALE' in wait, (
        f'fixture error: plan must already hold the STALE ticket: {plan_out!r}')
    proc = _run(BOARD, 'transition', job, 'WP-01', 'RUNNING', cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, (
        f'row 4b bypass succeeds today: transition RUNNING starts a package '
        f'whose Ticket is STALE (exit {proc.returncode}) — `plan` refuses it, '
        'the transition must give the same answer')
    assert 'Traceback' not in proc.stderr
    assert 'STALE' in out or 'split-pending' in out, (
        f'row 4b: the refusal must name the STALE ticket: {out.strip()!r}')
    assert _rows(job)['WP-01'][1] == 'TODO', (
        'row 4b: the refused dispatch must leave WP-01 TODO')


# ------------------------------------------------------------------ bypass 5

@pytest.mark.parametrize('locked', [
    'src/*.py',        # glob counts as its whole directory
    'SRC/a.py',        # case-insensitive
    'src/../src/a.py',  # .. resolves inside
])
def test_p3_path_lock_conflicts(tmp_path, locked):
    """Row 5a: `src/*.py`, `SRC/a.py` and `src/../src/a.py` overlap
    `src/a.py`; today overlaps() misses all three, so both packages dispatch
    and write the same file (C8)."""
    specs = [_spec('WP-01', may=(locked,), gate='python gate1.py', check='C-01'),
             _spec('WP-02', may=('src/a.py',), gate='python gate2.py', check='C-02')]
    job = _init_job(tmp_path, specs)
    proc = _run(BOARD, 'plan', job, '--slots', '2',
                '--separate-worktrees', cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-01' in dispatch, f'fixture error: WP-01 must dispatch: {out!r}'
    assert 'lock conflict with WP-01 (may-touch)' in wait, (
        f'row 5a bypass succeeds today: `{locked}` does not conflict with '
        f'`src/a.py`, both packages dispatch (wait={wait!r}) — the lock must '
        'cover globs, case and `..`')


@pytest.mark.parametrize('escaping', ['../x.py', 'C:/outside/x.py'])
def test_p3_escaping_lock_refused(tmp_path, escaping):
    """Row 5b: a May-touch that leaves the project (`../x.py`) or is an
    absolute path is refused. Today it is accepted and dispatched."""
    specs = [_spec('WP-01', may=(escaping,), gate='python gate1.py', check='C-01')]
    job = _write_job(tmp_path, specs)
    assert _run(BOARD, 'confirm-goal', job).returncode == 0
    init = _run(BOARD, 'init', '--plan', job / 'PLAN.md', job)
    if init.returncode != 0:
        # Refusing at init is also a correct placement for the escape check.
        out = init.stdout + init.stderr
        assert 'Traceback' not in init.stderr
        assert 'WP-01' in out or escaping in out or 'path' in out.lower(), out
        return
    proc = _run(BOARD, 'plan', job, '--slots', '1', cwd=tmp_path)
    out = proc.stdout + proc.stderr
    assert 'Traceback' not in proc.stderr
    dispatch, wait = _sections(proc.stdout)
    assert 'WP-01' not in dispatch, (
        f'row 5b bypass succeeds today: the escaping May-touch `{escaping}` '
        f'is dispatched (exit {proc.returncode}) — `..` leaving the project '
        'and absolute paths must be refused')


# ------------------------------------------------------------------ bypass 6

PAST_ISO = '2020-01-01T00:00:00+00:00'
PAST_EPOCH = 1577836800  # 2020-01-01T00:00:00Z


def test_p3_usage_with_passed_resets_is_unknown(tmp_path, capsys):
    """Row 6: usage data whose window already reset (resets_at in the past) is
    yesterday's picture. Today it prints ALLOW at 10% and the guard exits 0;
    after Phase 3 stale data is UNKNOWN (exit 4) and paid dispatch stops."""
    (tmp_path / '.claude.json').write_text(json.dumps({
        'cachedUsageUtilization': {'utilization': {
            'five_hour': {'utilization_precise': 10, 'resets_at': PAST_ISO},
            'seven_day': {'utilization_precise': 10, 'resets_at': PAST_ISO},
        }}}), encoding='utf-8')
    codex = tmp_path / '.codex' / 'sessions' / '2020' / '01' / '01' / 'rollout-old.jsonl'
    codex.parent.mkdir(parents=True)
    codex.write_text(json.dumps({'payload': {'rate_limits': {
        'primary': {'used_percent': 10, 'resets_at': PAST_EPOCH},
        'secondary': {'used_percent': 10, 'resets_at': PAST_EPOCH},
    }}}) + '\n', encoding='utf-8')
    code = usage_picture.main(['--guard'], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 4, (
        f'row 6 bypass succeeds today: a passed resets_at still prints ALLOW '
        f'and the guard exits {code} (output={out.strip()!r}) — stale usage '
        'data must be UNKNOWN, so paid dispatch stops')
    assert 'UNKNOWN' in out and 'ALLOW' not in out, (
        f'row 6: every stale window must print UNKNOWN, never ALLOW: '
        f'{out.strip()!r}')
