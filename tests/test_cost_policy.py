import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))
from predispatch import load_policy

ROOT = Path(__file__).resolve().parent.parent


def test_repo_policy_values():
    policy = load_policy(ROOT / 'cost_policy.yaml')
    assert 'paid_requires_approval' not in policy
    assert policy['single_lane_models'] == ['qwen']
    assert policy['forbidden_builder_harnesses'] == ['pi']
    assert policy['free_models'] == [
        'nvidia/qwen/qwen4-35b-a3b', 'opencode/muse-ember-1.1-free',
        'opencode/qwen3-coder-free', 'openrouter/qwen/qwen3-coder:free',
        'nvidia/stepfun-ai/step-5-preview', 'opencode/iceman-free']
    assert policy['max_concurrent_paid'] == 1
    assert policy['max_attempts'] == 2
    assert policy['usage_guard_block_stops_paid'] is True
    assert policy['usage_guard_unknown_stops_paid'] is True


def test_defaults_fill_missing_keys(tmp_path):
    path = tmp_path / 'policy.yaml'
    path.write_text('max_concurrent_paid: 3\n', encoding='utf-8')
    policy = load_policy(path)
    assert policy['max_concurrent_paid'] == 3
    assert policy['single_lane_models'] == []
    assert policy['forbidden_builder_harnesses'] == []
    assert policy['max_attempts'] == 2


def test_inline_policy_lists(tmp_path):
    path = tmp_path / 'policy.yaml'
    path.write_text('single_lane_models: [family-a, family-b]\n'
                    'forbidden_builder_harnesses: []\n', encoding='utf-8')
    policy = load_policy(path)
    assert policy['single_lane_models'] == ['family-a', 'family-b']
    assert policy['forbidden_builder_harnesses'] == []
