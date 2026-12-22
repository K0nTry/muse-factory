import hashlib, subprocess, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))
import predispatch
import store
from board import compute_goal_hash, compute_plan_hash
from ticket_lint import NON_BUILDER_LANES, canonical_rules

ROOT = Path(__file__).resolve().parent.parent
PREDISPATCH = ROOT / 'scripts' / 'predispatch.py'
BOARD = ROOT / 'scripts' / 'board.py'
BOARD_HEADER = ('| WP | Status | Wave | Depends on | Conflicts with | Owner |'
                ' Attempt | Updated | Note | Ticket |')
INTENT_SECTIONS = ('Owner words', 'Goal', 'Bar', 'Must not change', 'Speed and cost',
                   'Proof of done', 'Gates')


def _gsd_trace(job, wp, proven=True):
    """Recorded GSD load trace under evidence/, the format the flow keeps."""
    edir = Path(job) / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    if proven:
        line = ('GSD PROVEN skill=gsd-fast '
                'path=C:/work/.opencode/skills/gsd-fast/SKILL.md')
    else:
        line = 'Skills: gsd=core:gsd-fast (declaration only, no session proof)'
    (edir / f'gsd-load-{wp}.txt').write_text(line + '\n', encoding='utf-8')


def _ticket(job, wp, paid='no', approval='not-required', model=None, effort='max',
            rules=None, harness='opencode', lane='builder', skills=None, difficulty=None,
            gsd=True, may_touch=None, cost_lock=None):
    tdir = job / 'tickets'
    tdir.mkdir(parents=True, exist_ok=True)
    block = canonical_rules(lane) if rules is None else rules
    suffix = f'{block}\n' if block else ''
    if model is None:
        model = 'gpt-6.2-sol' if paid == 'yes' else 'opencode/muse-ember-1.1-free'
    fields = {'Harness': harness, 'Lane': lane, 'Model': model, 'Effort': effort,
              'Paid': paid, 'Approval': approval, 'Skills': skills, 'Difficulty': difficulty}
    header = ''.join(f'{key}: {value}\n' for key, value in fields.items() if value is not None)
    if cost_lock is not None:
        header += f'cost_lock: {cost_lock}\n'
    touch = ''
    if may_touch:
        touch = 'May touch:\n' + ''.join(f'- {p}\n' for p in may_touch)
    path = tdir / f'{wp}.md'
    path.write_text(f'# {wp}\nMilestone: M1\n{header}{touch}{suffix}', encoding='utf-8')
    if not (job / 'INTENT.md').exists():
        _intent(job)
    if gsd:
        _gsd_trace(job, wp)
    return path


def _board(job, rows):
    lines = [BOARD_HEADER, '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for wp, status, attempt in rows:
        lines.append(f'| {wp} | {status} | 1 | none | - | - | {attempt} | - | - | - |')
    (job / 'BOARD.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _guard(code, calls):
    def fn():
        calls.append(code)
        return code
    return fn


def _approve(job, wp, model='gpt-6.2-sol', scope=None, words='owner approved'):
    ticket = job / 'tickets' / f'{wp}.md'
    th = hashlib.sha256(ticket.read_bytes()).hexdigest() if ticket.exists() else ''
    store.append(job, {
        'type': 'approve', 'wp': wp, 'model': model,
        'scope': scope if scope is not None else wp,
        'words': words, 'ticket': th, 'ts': '2026-01-01T00:00:00Z',
    })


def test_free_allow_without_usage_call(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    calls = []
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(3, calls))
    assert decision == 'ALLOW' and reasons == []
    assert calls == []


def _intent(job, missing=None):
    text = '# Intent\n\n' + '\n'.join(f'## {section}\n\nAgreed details.\n'
                                    for section in INTENT_SECTIONS if section != missing)
    (job / 'INTENT.md').write_text(text, encoding='utf-8')


@pytest.mark.parametrize('difficulty', [None, 'S', 'M', 'L'])
def test_missing_intent_blocks(tmp_path, difficulty):
    _ticket(tmp_path, 'WP-001', difficulty=difficulty)
    (tmp_path / 'INTENT.md').unlink()
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('BLOCK', ['missing INTENT.md'])


@pytest.mark.parametrize('difficulty', ['M', 'L'])
@pytest.mark.parametrize('section', INTENT_SECTIONS)
def test_incomplete_intent_blocks(tmp_path, difficulty, section):
    _ticket(tmp_path, 'WP-001', difficulty=difficulty)
    _intent(tmp_path, missing=section)
    assert predispatch.check(tmp_path, 'WP-001')[:2] == (
        'BLOCK', [f'INTENT.md missing section: {section}'])


@pytest.mark.parametrize('difficulty', ['M', 'L'])
def test_complete_intent_allows(tmp_path, difficulty):
    _ticket(tmp_path, 'WP-001', difficulty=difficulty)
    _intent(tmp_path)
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('ALLOW', [])


@pytest.mark.parametrize('headings_only', [False, True])
def test_unfilled_intent_blocks(tmp_path, headings_only):
    _ticket(tmp_path, 'WP-001', difficulty='S')
    text = (ROOT / 'templates' / 'intent.md').read_text(encoding='utf-8')
    if headings_only:
        text = '\n'.join(line for line in text.splitlines() if line.startswith('#'))
    (tmp_path / 'INTENT.md').write_text(text, encoding='utf-8')
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-001')
    assert decision == 'BLOCK'
    # Factory delivery bar is pre-filled in the template Bar section.
    expected = [name for name in INTENT_SECTIONS
                if headings_only or name != 'Bar']
    assert reasons == [f'INTENT.md empty section: {name}' for name in expected]


def test_board_transition_requires_intent(tmp_path):
    (tmp_path / 'tickets').mkdir(parents=True)
    plan_text = (
        'Plan rev: r1\nGoal milestone: M1\nDesign anchors: docs/arch.md\n'
        'Goal: ship the feature\nDone means: tests pass\nNot-count example: draft only\n'
        'Frozen: none\nAllowed paths: src/, docs/\n\n'
        '### WP-001: t\nMilestone: M1\nGoal: goal text\nDifficulty: S\nDepends on: none\n'
        'May touch:\n- src/a.py\nTasks:\n1. do it\nGate: python -m pytest -q\n'
        'Checks:\nC-01: check text\n')
    (tmp_path / 'PLAN.md').write_text(plan_text, encoding='utf-8')
    rules = canonical_rules('builder')
    (tmp_path / 'tickets' / 'WP-001.md').write_text(
        '# WP-001: t\nGoal: goal text\nMilestone: M1\nPlan rev: r1\nDifficulty: S\n'
        'Harness: opencode\nLane: builder\nModel: opencode/muse-ember-1.1-free\n'
        'Effort: max\nPaid: no\nApproval: not-required\nDepends on: none\n'
        'May touch:\n- src/a.py\nContext: do the task.\nTasks:\n1. do it\n'
        'Checks:\n- C-01: check text\nGate: python -m pytest -q\n'
        'Return: write returns/WP-001.md (do not commit it) and stop.\n'
        + rules + '\n', encoding='utf-8')
    _board(tmp_path, [('WP-001', 'TODO', 0)])
    (tmp_path / 'GOAL-REQUEST.md').write_text('Ship the feature.\n', encoding='utf-8')
    state = tmp_path / 'STATE.md'
    intent = tmp_path / 'INTENT.md'

    # INTENT.md missing -> confirm-goal/goal gate refuses (INTENT required).
    intent.unlink(missing_ok=True)
    proc = subprocess.run([sys.executable, str(BOARD), 'confirm-goal', str(tmp_path)],
                          capture_output=True, text=True, encoding='utf-8')
    assert proc.returncode == 2
    assert 'INTENT.md' in (proc.stdout + proc.stderr)

    def record_confirmation():
        state.write_text(
            f'Goal confirmed hash: goal={compute_goal_hash(tmp_path)} plan={compute_plan_hash(tmp_path)}\n'
            'Goal confirmed at: 2026-01-01T00:00:00Z declared by muse\n'
            'Goal confirmed by: muse\n', encoding='utf-8')

    def transition():
        command = [sys.executable, str(BOARD), 'transition', str(tmp_path), 'WP-001', 'RUNNING']
        return subprocess.run(command, capture_output=True, text=True, encoding='utf-8')

    template = (ROOT / 'templates' / 'intent.md').read_text(encoding='utf-8')
    intent.write_text(template, encoding='utf-8')
    record_confirmation()
    proc = transition()
    assert proc.returncode == 3 and 'PREDISPATCH BLOCK: INTENT.md empty section:' in proc.stderr
    assert '| WP-001 | TODO |' in (tmp_path / 'BOARD.md').read_text(encoding='utf-8')

    _intent(tmp_path)
    _gsd_trace(tmp_path, 'WP-001')
    proc = transition()
    assert proc.returncode == 2 and ('goal hash mismatch' in proc.stderr.lower() or 'drift' in proc.stderr.lower())

    record_confirmation()
    proc = transition()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert '| WP-001 | RUNNING |' in (tmp_path / 'BOARD.md').read_text(encoding='utf-8')


def test_paid_without_approval_block(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='not-required')
    _board(job, [('WP-001', 'TODO', 0)])
    calls = []
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(0, calls))
    assert decision == 'BLOCK'
    assert calls == []
    assert any('Paid=yes without Approval' in r for r in reasons)


def test_paid_fake_approval_block_no_guard_call(tmp_path):
    job = tmp_path / 'job'
    job.mkdir(parents=True)
    _board(job, [('WP-001', 'TODO', 0)])
    for approval in ('n/a', 'N/A', 'none', '-'):
        _ticket(job, 'WP-001', paid='yes', approval=approval)
        calls = []
        decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(0, calls))
        assert decision == 'BLOCK', (approval, reasons)
        assert calls == [], approval
        assert any('Paid=yes without Approval' in r for r in reasons), (approval, reasons)


def test_paid_usage_block_and_unknown_block(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='approved')
    _board(job, [('WP-001', 'TODO', 0)])
    _approve(job, 'WP-001', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 3)
    assert decision == 'BLOCK' and 'usage guard BLOCK' in reasons
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 4)
    assert decision == 'BLOCK' and 'usage guard UNKNOWN' in reasons
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'ALLOW' and reasons == []


def test_second_concurrent_paid_block(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='approved')
    _ticket(job, 'WP-002', paid='yes', approval='approved')
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    _approve(job, 'WP-002', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(job, 'WP-002', guard_fn=lambda: 0)
    assert decision == 'BLOCK'
    assert any('max_concurrent_paid' in r for r in reasons)


def test_attempt_cap_block(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    import store
    for i in range(2):
        store.append(job, {'type': 'dispatched', 'wp': 'WP-001', 'n': i})
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'BLOCK'
    assert any('attempt cap' in r for r in reasons)


def test_missing_ticket_block(tmp_path):
    job = tmp_path / 'job'
    job.mkdir()
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'BLOCK' and 'missing ticket' in reasons


def test_log_line_appended(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='not-required')
    _board(job, [('WP-001', 'TODO', 0)])
    predispatch.check_and_log(job, 'WP-001', guard_fn=lambda: 0)
    lines = (job / 'predispatch.log').read_text(encoding='utf-8').splitlines()
    assert len(lines) == 1
    assert 'ticket=WP-001' in lines[0] and 'paid=yes' in lines[0]
    assert 'decision=BLOCK' in lines[0] and 'model=' in lines[0]


def test_cli_exit_codes(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    proc = subprocess.run([sys.executable, str(PREDISPATCH), str(job), 'WP-001'],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')
    assert proc.returncode == 0 and proc.stdout.strip() == 'ALLOW WP-001'
    _ticket(job, 'WP-001', paid='yes', approval='not-required')
    proc = subprocess.run([sys.executable, str(PREDISPATCH), str(job), 'WP-001'],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')
    assert proc.returncode == 3
    assert proc.stdout.startswith('BLOCK WP-001:')
    assert 'Paid=yes without Approval' in proc.stdout


def test_missing_rules_block_and_cli_exit_3(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', rules='')
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'BLOCK' and 'missing Rules' in reasons
    proc = subprocess.run([sys.executable, str(PREDISPATCH), str(job), 'WP-001'],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')
    assert proc.returncode == 3
    assert proc.stdout.startswith('BLOCK WP-001:')
    assert 'missing Rules' in proc.stdout


def test_altered_rules_block(tmp_path):
    job = tmp_path / 'job'
    altered = canonical_rules().replace('level lite', 'level full', 1)
    assert altered != canonical_rules()
    _ticket(job, 'WP-001', rules=altered)
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'BLOCK'
    assert 'Rules differs from canonical template' in reasons


def test_canonical_rules_allow(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'ALLOW' and reasons == []


def test_paid_sol_medium_with_wave2_owner_approval(tmp_path):
    _ticket(tmp_path, 'WP-001', harness='codex', lane='U1', model='gpt-6.2-sol',
            effort='medium', paid='yes', approval='owner-approved-2026-12-18-sol-medium-wave2')
    _board(tmp_path, [('WP-001', 'TODO', 0)])
    _approve(tmp_path, 'WP-001', model='gpt-6.2-sol')
    calls = []
    decision, reasons, _ = predispatch.check(
        tmp_path, 'WP-001', guard_fn=_guard(0, calls))
    assert (decision, reasons, calls) == ('ALLOW', [], [0])


def test_orchestrator_with_fable_loop_and_policy_model(tmp_path):
    _ticket(tmp_path, 'WP-001', lane='orchestrator', effort='thinking',
            skills='fable-loop', model='nvidia/qwen/qwen4-35b-a3b')
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('ALLOW', [])


@pytest.mark.parametrize('harness', ['pi', 'pi-coding-agent', 'PI-Coding-Agent'])
def test_builder_harness_block(tmp_path, harness):
    _ticket(tmp_path, 'WP-001', harness=harness, lane='U1')
    command = [sys.executable, str(PREDISPATCH), str(tmp_path), 'WP-001']
    proc = subprocess.run(command, capture_output=True, text=True, encoding='utf-8')
    assert proc.returncode == 3 and proc.stdout.startswith('BLOCK WP-001:')
    assert f"builder harness {harness.lower()} is not allowed" in proc.stdout


@pytest.mark.parametrize('lane', NON_BUILDER_LANES)
def test_pi_non_builder_lane_allows(tmp_path, lane):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', harness='pi', lane=lane)
    _board(job, [('WP-001', 'TODO', 0)])
    calls = []
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=_guard(3, calls))
    assert (decision, reasons, calls) == ('ALLOW', [], [])


def test_pi_builder_lane_blocks_with_harness_reason(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', harness='pi', lane='builder')
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', guard_fn=lambda: 0)
    assert (decision, reasons) == ('BLOCK', ['builder harness pi is not allowed'])


def test_ticket_lane_with_builder_rules_blocks(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', lane='ticket', rules=canonical_rules())
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001')
    assert (decision, reasons) == ('BLOCK', ['Rules differs from canonical template'])


def test_builder_lane_with_non_builder_rules_blocks(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', lane='builder', rules=canonical_rules('ticket'))
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001')
    assert (decision, reasons) == ('BLOCK', ['Rules differs from canonical template'])


def test_non_builder_lane_log_one_line_per_check(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', harness='pi', lane='ticket')
    _ticket(job, 'WP-002', harness='pi', lane='builder')
    _board(job, [('WP-001', 'TODO', 0), ('WP-002', 'TODO', 0)])
    log = job / 'predispatch.log'
    for count, (wp, decision) in enumerate((('WP-001', 'ALLOW'),
                                             ('WP-002', 'BLOCK')), 1):
        predispatch.check_and_log(job, wp, guard_fn=lambda: 0)
        lines = log.read_text(encoding='utf-8').splitlines()
        assert len(lines) == count
        assert f'ticket={wp}' in lines[-1]
        assert 'paid=no' in lines[-1] and f'decision={decision}' in lines[-1]


@pytest.mark.parametrize('skills', [None, 'unlazy', 'fable-loop-disabled'])
def test_orchestrator_without_fable_loop_blocks(tmp_path, skills):
    _ticket(tmp_path, 'WP-001', lane='orchestrator', skills=skills,
            model='nvidia/qwen/qwen4-35b-a3b')
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-001')
    assert (decision, reasons) == ('BLOCK', ['orchestrator requires Skills: fable-loop'])


def test_two_active_qwen_lanes_allow_without_policy_lock(tmp_path):
    # No forced model names: repo policy locks no model, so two qwen lanes
    # (different files) dispatch by the ordinary rules only.
    _ticket(tmp_path, 'WP-001', lane='U1', model='opencode/qwen3-coder-free',
            may_touch=['src/a.py'])
    _ticket(tmp_path, 'WP-002', lane='U2', model='openrouter/Qwen/qwen3-coder:free',
            may_touch=['src/b.py'])
    _ticket(tmp_path, 'WP-003', lane='U3', may_touch=['src/c.py'])
    _board(tmp_path, [('WP-001', 'RUNNING', 0), ('WP-002', 'VERIFY', 0),
                      ('WP-003', 'TODO', 0)])
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-003', policy_dirty=False)
    assert (decision, reasons) == ('ALLOW', [])


def test_policy_listed_single_lane_counts_candidate_and_ignores_finished(tmp_path):
    # The generic single-lane mechanism only bites when policy lists a name.
    for wp in ('WP-001', 'WP-002'):
        _ticket(tmp_path, wp, lane=wp, model='opencode/qwen3-coder-free')
    policy_path = tmp_path / 'policy.yaml'
    policy_path.write_text(
        'single_lane_models: [qwen]\n'
        'free_models: [opencode/qwen3-coder-free, opencode/muse-ember-1.1-free]\n',
        encoding='utf-8')
    for status, expected in (('RUNNING', 'BLOCK'), ('DONE', 'ALLOW')):
        _board(tmp_path, [('WP-001', status, 0), ('WP-002', 'TODO', 0)])
        assert predispatch.check(tmp_path, 'WP-002', policy=policy_path,
                                 policy_dirty=False)[0] == expected


def test_dispatch_uses_model_and_harness_lists_from_policy(tmp_path):
    _ticket(tmp_path, 'WP-001', model='vendor/custom-v1:free')
    _ticket(tmp_path, 'WP-002', model='vendor/custom-v2-free', harness='local-agent')
    _board(tmp_path, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    policy_free = tmp_path / 'policy_free.yaml'
    policy_free.write_text('free_models: [vendor/custom-v1:free, vendor/custom-v2-free]\n',
                           encoding='utf-8')
    policy_path = tmp_path / 'policy.yaml'
    policy_path.write_text('single_lane_models: [custom]\n'
                           'forbidden_builder_harnesses: [local]\n'
                           'free_models: [vendor/custom-v1:free, vendor/custom-v2-free]\n',
                           encoding='utf-8')
    assert predispatch.check(tmp_path, 'WP-002', policy=policy_free)[:2] == ('ALLOW', [])
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-002', policy=policy_path)
    assert decision == 'BLOCK'
    assert reasons == ['builder harness local-agent is not allowed',
                       'more than one active custom lane on BOARD including this dispatch']


@pytest.mark.parametrize('missing', ['Harness', 'Lane', 'Model', 'Effort', 'Paid', 'Approval'])
def test_missing_dispatch_field_blocks(tmp_path, missing):
    path = _ticket(tmp_path, 'WP-001')
    lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
    path.write_text(''.join(line for line in lines if not line.startswith(f'{missing}:')),
                    encoding='utf-8')
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-001')
    assert decision == 'BLOCK' and f'missing {missing}' in reasons


@pytest.mark.parametrize(('overrides', 'reason'), [
    ({'effort': 'turbo'}, 'invalid Effort: turbo'),
    ({'paid': 'maybe'}, 'invalid Paid: maybe'),
    ({'paid': 'yes', 'approval': 'rejected'}, 'Approval rejected'),
    ({'paid': 'yes', 'approval': 'not_required_with_reason: waived'}, 'Paid=yes without Approval'),
    ({'paid': 'yes', 'approval': 'approved', 'model': 'opencode/muse-ember-1.1-free'},
     'Paid=yes disagrees with free Model'),
    ({'paid': 'yes', 'approval': 'approved', 'model': 'openrouter/qwen/qwen3-coder:free'},
     'Paid=yes disagrees with free Model'),
])
def test_inconsistent_dispatch_field_blocks(tmp_path, overrides, reason):
    _ticket(tmp_path, 'WP-001', **overrides)
    calls = []
    decision, reasons, _ = predispatch.check(
        tmp_path, 'WP-001', guard_fn=_guard(0, calls))
    assert decision == 'BLOCK' and reason in reasons
    assert calls == []


def test_conflicting_model_declarations_block(tmp_path):
    path = _ticket(tmp_path, 'WP-001')
    text = path.read_text(encoding='utf-8').replace('Effort:', 'Model: gpt-6.2-sol\nEffort:')
    path.write_text(text, encoding='utf-8')
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-001')
    assert decision == 'BLOCK' and 'duplicate Model' in reasons


def test_paid_model_declared_free_blocks_and_runs_guard(tmp_path):
    _ticket(tmp_path, 'WP-001', model='gpt-6.2-sol', paid='no')
    calls = []
    decision, reasons, _ = predispatch.check_and_log(
        tmp_path, 'WP-001', guard_fn=_guard(3, calls))
    assert decision == 'BLOCK'
    assert 'Paid=no disagrees with paid Model' in reasons
    assert 'usage guard BLOCK' in reasons
    assert calls == [3]
    assert 'paid=yes' in (tmp_path / 'predispatch.log').read_text(encoding='utf-8')


def test_mislabeled_active_paid_model_counts_toward_limit(tmp_path):
    _ticket(tmp_path, 'WP-001', model='gpt-6.2-sol', paid='no')
    _ticket(tmp_path, 'WP-002', paid='yes', approval='approved')
    _board(tmp_path, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    _approve(tmp_path, 'WP-002', model='gpt-6.2-sol')
    decision, reasons, _ = predispatch.check(tmp_path, 'WP-002', guard_fn=lambda: 0)
    assert (decision, reasons) == ('BLOCK', ['max_concurrent_paid reached (1/1)'])


def test_owner_free_models_listed_is_free_without_guard(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', model='nvidia/qwen/qwen4-35b-a3b', paid='no')
    _board(job, [('WP-001', 'TODO', 0)])
    calls = []
    decision, reasons, _f = predispatch.check_and_log(
        job, 'WP-001', guard_fn=_guard(3, calls))
    assert (decision, reasons, calls) == ('ALLOW', [], [])
    line = (job / 'predispatch.log').read_text(encoding='utf-8').splitlines()[-1]
    assert 'paid=no' in line and 'decision=ALLOW' in line


def test_unknown_paid_model_without_free_suffix_blocks(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', model='vendor/custom-model', paid='no')
    _board(job, [('WP-001', 'TODO', 0)])
    calls = []
    decision, reasons, _f = predispatch.check(
        job, 'WP-001', guard_fn=_guard(0, calls))
    assert decision == 'BLOCK'
    assert 'Paid=no disagrees with paid Model' in reasons


def test_retry_same_ticket_model_after_failure_blocks(tmp_path):
    job = tmp_path / 'job'
    path = _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    ticket_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    store.append(job, {
        'type': 'dispatched', 'wp': 'WP-001', 'ticket': ticket_hash,
        'model': 'opencode/muse-ember-1.1-free', 'ts': '2026-01-01T00:00:00Z',
    })
    store.append(job, {
        'type': 'rejected', 'wp': 'WP-001', 'fcode': 'F4',
        'ts': '2026-01-01T00:05:00Z',
    })
    assert predispatch.check(job, 'WP-001')[:2] == (
        'BLOCK', ['same ticket and model as last dispatch after failure F4: '
                  'reroute to Muse before retrying'])

    # a failure stamped before the dispatch is not a retry blocker
    job2 = tmp_path / 'job2'
    path2 = _ticket(job2, 'WP-001')
    _board(job2, [('WP-001', 'TODO', 0)])
    store.append(job2, {
        'type': 'dispatched', 'wp': 'WP-001',
        'ticket': hashlib.sha256(path2.read_bytes()).hexdigest(),
        'model': 'opencode/muse-ember-1.1-free', 'ts': '2026-01-01T00:10:00Z',
    })
    store.append(job2, {
        'type': 'rejected', 'wp': 'WP-001', 'ts': '2026-01-01T00:05:00Z',
    })
    assert predispatch.check(job2, 'WP-001')[:2] == ('ALLOW', [])


# --- WP-03: GSD load trace required before a builder dispatch -------------

def test_builder_without_gsd_trace_blocks(tmp_path):
    _ticket(tmp_path, 'WP-001', gsd=False)
    decision, reasons, _f = predispatch.check(tmp_path, 'WP-001')
    assert (decision, reasons) == ('BLOCK', ['GSD missing'])


def test_builder_gsd_missing_cli_exit3(tmp_path):
    _ticket(tmp_path, 'WP-001', gsd=False)
    proc = subprocess.run([sys.executable, str(PREDISPATCH), str(tmp_path), 'WP-001'],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace')
    assert proc.returncode == 3
    assert proc.stdout.strip() == 'BLOCK WP-001: GSD missing'


def test_gsd_trace_without_proven_line_blocks(tmp_path):
    _ticket(tmp_path, 'WP-001', gsd=False)
    _gsd_trace(tmp_path, 'WP-001', proven=False)
    decision, reasons, _f = predispatch.check(tmp_path, 'WP-001')
    assert (decision, reasons) == ('BLOCK', ['GSD missing'])


def test_gsd_trace_allows_builder(tmp_path):
    _ticket(tmp_path, 'WP-001')  # default: recorded GSD PROVEN trace present
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('ALLOW', [])


@pytest.mark.parametrize('lane', NON_BUILDER_LANES)
def test_non_builder_lane_needs_no_gsd_trace(tmp_path, lane):
    _ticket(tmp_path, 'WP-001', harness='pi', lane=lane, gsd=False)
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('ALLOW', [])


def test_orchestrator_lane_needs_no_gsd_trace(tmp_path):
    _ticket(tmp_path, 'WP-001', lane='orchestrator', effort='thinking',
            skills='fable-loop', gsd=False, model='nvidia/qwen/qwen4-35b-a3b')
    assert predispatch.check(tmp_path, 'WP-001')[:2] == ('ALLOW', [])


def test_builder_gsd_missing_blocks_even_with_paid_approval(tmp_path):
    _ticket(tmp_path, 'WP-001', paid='yes', approval='approved', gsd=False)
    _board(tmp_path, [('WP-001', 'TODO', 0)])
    _approve(tmp_path, 'WP-001', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(tmp_path, 'WP-001', guard_fn=lambda: 0)
    assert decision == 'BLOCK'
    assert 'GSD missing' in reasons


def test_run_guard_judges_only_model_provider(monkeypatch):
    seen = []
    monkeypatch.setattr(predispatch.subprocess, 'run',
                        lambda cmd, **kw: seen.append(cmd) or type('P', (), {'returncode': 0})())
    expected = {'claude-sonnet-5-5': ['--provider', 'claude'],
                'gpt-6.3-astra': ['--provider', 'codex'],
                'opencode/iceman-free': []}
    for model, extra in expected.items():
        assert predispatch._run_guard(model) == 0
        assert seen[-1][2:] == ['--guard', *extra]


# --- close-gaps lane C: cost lock, no forced models, file conflicts -------

def test_orchestrator_any_model_allowed(tmp_path):
    _ticket(tmp_path, 'WP-001', lane='orchestrator', effort='thinking',
            skills='fable-loop', model='opencode/qwen3-coder-free')
    assert predispatch.check(tmp_path, 'WP-001', policy_dirty=False)[:2] == ('ALLOW', [])


def test_attempt_cap_ignores_attempt_exception(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    for i in range(2):
        store.append(job, {'type': 'dispatched', 'wp': 'WP-001', 'n': i})
    store.append(job, {'type': 'attempt_exception', 'wp': 'WP-001'})
    evs = store.read_events(job)
    assert predispatch.effective_attempt_cap(evs, 'WP-001', 2) == 2
    decision, reasons, _f = predispatch.check(job, 'WP-001', policy_dirty=False)
    assert decision == 'BLOCK' and any('attempt cap' in r for r in reasons)


def test_cost_lock_in_ticket_raises_paid_cap(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='approved')
    _ticket(job, 'WP-002', paid='yes', approval='approved', cost_lock=2)
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    _approve(job, 'WP-002', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(job, 'WP-002', guard_fn=lambda: 0,
                                              policy_dirty=False)
    assert (decision, reasons) == ('ALLOW', [])


def test_cost_lock_in_plan_raises_paid_cap(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='approved')
    _ticket(job, 'WP-002', paid='yes', approval='approved')
    (job / 'PLAN.md').write_text('cost_lock: 2\nWork packages:\n', encoding='utf-8')
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    _approve(job, 'WP-002', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(job, 'WP-002', guard_fn=lambda: 0,
                                              policy_dirty=False)
    assert (decision, reasons) == ('ALLOW', [])


def test_cost_lock_one_still_blocks_second_paid(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', paid='yes', approval='approved')
    _ticket(job, 'WP-002', paid='yes', approval='approved', cost_lock=1)
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    _approve(job, 'WP-002', model='gpt-6.2-sol')
    decision, reasons, _f = predispatch.check(job, 'WP-002', guard_fn=lambda: 0,
                                              policy_dirty=False)
    assert decision == 'BLOCK'
    assert any('max_concurrent_paid reached (1/1)' in r for r in reasons)


def test_cost_lock_raises_door_per_provider_cap(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', model='vendor/model-a-free', may_touch=['src/a.py'])
    _ticket(job, 'WP-002', model='vendor/model-b-free', may_touch=['src/b.py'],
            cost_lock=2)
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    policy = tmp_path / 'policy.yaml'
    policy.write_text('free_models: [vendor/model-a-free, vendor/model-b-free]\n',
                      encoding='utf-8')
    decision, reasons, _f = predispatch.check(job, 'WP-002', policy=policy,
                                              door=True, policy_dirty=False)
    assert (decision, reasons) == ('ALLOW', [])


def test_uncommitted_cost_policy_blocks(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-001', policy_dirty=True)
    assert decision == 'BLOCK'
    assert any('uncommitted' in r and 'cost_policy' in r for r in reasons), reasons
    decision, reasons, _f = predispatch.check(job, 'WP-001', policy_dirty=False)
    assert (decision, reasons) == ('ALLOW', [])


def test_file_conflict_blocks_on_every_path(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may_touch=['src/a.py'])
    _ticket(job, 'WP-002', may_touch=['src/a.py', 'src/b.py'])
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    decision, reasons, _f = predispatch.check(job, 'WP-002', policy_dirty=False)
    assert decision == 'BLOCK'
    assert any('file conflict' in r and 'src/a.py' in r for r in reasons), reasons


def test_no_file_conflict_when_files_differ(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may_touch=['src/a.py'])
    _ticket(job, 'WP-002', may_touch=['src/b.py'])
    _board(job, [('WP-001', 'RUNNING', 0), ('WP-002', 'TODO', 0)])
    assert predispatch.check(job, 'WP-002', policy_dirty=False)[:2] == ('ALLOW', [])


def test_file_conflict_ignores_done_lane(tmp_path):
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', may_touch=['src/a.py'])
    _ticket(job, 'WP-002', may_touch=['src/a.py'])
    _board(job, [('WP-001', 'DONE', 0), ('WP-002', 'TODO', 0)])
    assert predispatch.check(job, 'WP-002', policy_dirty=False)[:2] == ('ALLOW', [])


def test_orchestrator_recorded_gsd_trace_allows_builder(tmp_path):
    # Pre-dispatch the builder session does not exist yet; the orchestrator
    # records its own supervision_watch --skills line into the WP trace file.
    job = tmp_path / 'job'
    _ticket(job, 'WP-001', gsd=False)
    edir = job / 'evidence'
    edir.mkdir(parents=True, exist_ok=True)
    (edir / 'gsd-load-WP-001.txt').write_text(
        'GSD PROVEN skill=gsd-fast path=C:/work/.opencode/skills/gsd-fast/SKILL.md '
        'recorded_by=orchestrator session=ses_orch\n', encoding='utf-8')
    assert predispatch.check(job, 'WP-001', policy_dirty=False)[:2] == ('ALLOW', [])


def test_retry_reason_preserves_f19_code(tmp_path):
    job = tmp_path / 'job'
    path = _ticket(job, 'WP-001')
    _board(job, [('WP-001', 'TODO', 0)])
    ticket_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    store.append(job, {
        'type': 'dispatched', 'wp': 'WP-001', 'ticket': ticket_hash,
        'model': 'opencode/muse-ember-1.1-free', 'ts': '2026-01-01T00:00:00Z',
    })
    store.append(job, {'type': 'rejected', 'wp': 'WP-001', 'fcode': 'F19',
                       'ts': '2026-01-01T00:05:00Z'})
    decision, reasons, _f = predispatch.check(job, 'WP-001', policy_dirty=False)
    assert decision == 'BLOCK' and any('F19' in r for r in reasons), reasons
