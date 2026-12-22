import subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))
import predispatch
from predispatch import load_policy

ROOT = Path(__file__).resolve().parent.parent


def test_repo_policy_values():
    policy = load_policy(ROOT / 'cost_policy.yaml')
    assert 'paid_requires_approval' not in policy
    # No forced model names: stations are roles, the owner picks models.
    assert policy['single_lane_models'] == []
    assert policy['orchestrator_models'] == []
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
    assert policy['orchestrator_models'] == []
    assert policy['forbidden_builder_harnesses'] == []
    assert policy['max_attempts'] == 2


def test_inline_policy_lists(tmp_path):
    path = tmp_path / 'policy.yaml'
    path.write_text('single_lane_models: [family-a, family-b]\n'
                    'forbidden_builder_harnesses: []\n', encoding='utf-8')
    policy = load_policy(path)
    assert policy['single_lane_models'] == ['family-a', 'family-b']
    assert policy['forbidden_builder_harnesses'] == []


def test_policy_dirty_helper_uses_git_head(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()

    def git(*args):
        proc = subprocess.run(
            ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
             '-c', 'commit.gpgsign=false', *args],
            cwd=repo, capture_output=True, text=True, encoding='utf-8')
        assert proc.returncode == 0, proc.stderr

    git('init', '-q')
    policy_path = repo / 'cost_policy.yaml'
    policy_path.write_text('max_attempts: 2\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'base')
    assert predispatch._policy_dirty_on_disk(policy_path) is False
    policy_path.write_text('max_attempts: 9\n', encoding='utf-8')
    assert predispatch._policy_dirty_on_disk(policy_path) is True
    # A policy file outside any git repo is never dirty by this helper.
    outside = tmp_path / 'outside.yaml'
    outside.write_text('max_attempts: 9\n', encoding='utf-8')
    assert predispatch._policy_dirty_on_disk(outside) is False
