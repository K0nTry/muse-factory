"""Docs tests: entry-point paths, role flow headings, roles and rules text."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = ('AGENTS.md', 'CLAUDE.md', 'README.md', 'core/', 'docs/',
       'scripts/', 'templates/', 'tests/', 'adapter/')


def _ignored(path, patterns):
    for pattern in patterns:
        pattern = pattern.rstrip('/')
        if path == pattern or path.startswith(pattern + '/'):
            return True
    return False


def test_agent_paths_exist():
    patterns = [
        line.strip()
        for line in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        if line.strip() and not line.strip().startswith('#')
    ]
    files = [ROOT / 'AGENTS.md'] + sorted((ROOT / 'core').glob('*.md'))
    missing = []
    for file in files:
        for token in re.findall(r'`([^`\n]+)`', file.read_text(encoding='utf-8')):
            path = token.replace('\\', '/')
            if '<' in path or not path.startswith(TOP) or _ignored(path, patterns):
                continue
            if not (ROOT / path.rstrip('/')).exists():
                missing.append(f'{file.name}: {path}')
    assert not missing, 'missing backticked paths: ' + ', '.join(missing)


def test_flow_headings():
    text = (ROOT / 'core' / 'flow.md').read_text(encoding='utf-8')
    assert len(text.splitlines()) <= 215
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith('## ')]
    assert headings == [
        'Owner', 'Supervisor', 'New project', 'Architect', 'Orchestrator',
        'Ticket split', 'Streaming split', 'Amendment rules', 'Builder', 'Verify',
        'Retry and stop', 'Job close promotion', 'Delivery', 'External judgment', 'Cost',
    ]


def test_roles_judge_external():
    text = (ROOT / 'core' / 'roles.md').read_text(encoding='utf-8')
    assert 'different model family from the builder' in text
    assert 'Final product judgment is external (designer web chats), never Muse Factory itself.' in text


def test_rules_hard_limits():
    text = (ROOT / 'core' / 'rules.md').read_text(encoding='utf-8').lower()
    for phrase in ('2 attempts', 'partial return', 'scope drift',
                   'one correction', 'single delivery commit'):
        assert phrase in text, phrase


def test_claude_md_imports_agents():
    text = (ROOT / 'CLAUDE.md').read_text(encoding='utf-8')
    assert text.strip() == '@AGENTS.md'
    assert len(text.splitlines()) == 1


HUMAN_DOCS = ('README.md', 'docs/install.md')
CONNECT_SCAN = ('README.md', 'AGENTS.md', 'CLAUDE.md', '.gitignore',
                'adapter/config.example.yaml')


def test_human_paths_exist():
    patterns = [
        line.strip()
        for line in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        if line.strip() and not line.strip().startswith('#')
    ]
    missing = []
    checked = 0
    for name in HUMAN_DOCS:
        text = (ROOT / name).read_text(encoding='utf-8')
        for token in re.findall(r'`([^`\n]+)`', text):
            path = token.replace('\\', '/').rstrip('/')
            if '<' in path or not path.startswith(TOP) or _ignored(path, patterns):
                continue
            checked += 1
            if not (ROOT / path).exists():
                missing.append(f'{name}: {path}')
    assert checked >= 3, 'no human doc paths were checked'
    assert not missing, 'missing backticked paths: ' + ', '.join(missing)


def test_connect_md_removed():
    assert not (ROOT / 'docs' / 'connect.md').exists()
    files = [ROOT / name for name in CONNECT_SCAN]
    for folder, pattern in (('core', '*.md'), ('docs', '*.md'),
                            ('docs/factory-v1', '*.md'), ('templates', '*.md'),
                            ('scripts', '*.py')):
        files.extend(sorted((ROOT / folder).glob(pattern)))
    # tests/ is excluded because this test names the deleted file.
    hits = [
        str(file.relative_to(ROOT))
        for file in files
        if file.is_file() and 'connect.md' in file.read_text(encoding='utf-8')
    ]
    assert not hits, 'docs/connect.md still referenced: ' + ', '.join(hits)


def test_config_keys():
    text = (ROOT / 'adapter' / 'config.example.yaml').read_text(encoding='utf-8')
    keys = ('owner_language', 'designers', 'judges', 'architect', 'orchestrator',
            'supervisor', 'builders', 'max_attempts', 'paid_only_for',
            'heartbeat_minutes', 'state_max_age_minutes', 'package_timeout_minutes')
    for key in keys:
        assert re.search(rf'^{key}:', text, re.M), key
    assert 'app: muse' in text
    assert 'speaks_on: [exception, decision, paid-call, result]' in text
    assert 'favorites:' not in text
    assert 'model:' not in text
    assert 'paid_only_for: [plan, orchestrator, supervisor, decision, closer-after-stop]' in text
    assert 'judges: designers' in text
    assert 'max_attempts: 2' in text


def test_install_git_clone():
    text = (ROOT / 'docs' / 'install.md').read_text(encoding='utf-8').lower()
    assert 'git clone' in text
    assert 'zip' in text
    assert 'αρνείται' in text
    assert 'κατέβασέ το ως zip' not in text


def test_gitignore_runs():
    entries = [
        line.strip().rstrip('/')
        for line in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        if line.strip() and not line.strip().startswith('#')
    ]
    assert 'runs' in entries


def test_evidence_v1_section():
    text = (ROOT / 'docs' / 'evidence.md').read_text(encoding='utf-8')
    assert '## Muse Factory v1 (first real job)' in text
    section = text.split('## Muse Factory v1 (first real job)', 1)[1]
    assert 'UNPROVEN' in section
    assert ':\\Users\\' not in section
    assert not re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', section)


def test_readme_install_interface():
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert 'https://github.com/K0nTry/muse-factory.git' in text
    assert 'requirements-dev.txt' in text
    assert 'python -m pip install -r requirements-dev.txt' in text
    quick = text.split('## Quick start', 1)[1].split('## Repository map', 1)[0]
    assert '--core' in quick
    assert 'confirm-goal' in quick


def test_gate_resource_and_single_notes_documented():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    flow = (ROOT / 'core' / 'flow.md').read_text(encoding='utf-8')
    assert 'distinct `Gate resource:` names' in readme
    assert 'distinct `Gate resource:` names' in flow
    assert 'exactly one Notes field' in flow


def test_readme_licence_honesty():
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    low = text.lower()
    assert 'no open-source licence is granted yet' in low
    assert 'draft text prepared locally' not in low
    assert 'Licensed under the Apache License' not in text
    assert '[LICENSE](LICENSE)' not in text
    assert '[NOTICE](NOTICE)' not in text
    assert 'assets/readme-hero.jpg' in text


def test_trust_before_quick_start_and_agrees():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    trust = (ROOT / 'TRUST.md').read_text(encoding='utf-8')
    assert readme.index('TRUST.md') < readme.index('## Quick start')
    low = trust.lower()
    assert 'never push, merge, rebase, reset' in low
    assert 'no secrets in tracked files' in low
    assert 'runs/<job>/' in trust
    assert 'not proof' in low
    for token in re.findall(r'`([^`\n]+)`', trust):
        path = token.replace('\\', '/').rstrip('/')
        if '<' in path or '*' in path:
            continue
        if path.startswith(('scripts/', 'core/', 'docs/', 'templates/',
                            'adapter/', 'tests/')) or path in (
                'AGENTS.md', 'README.md', 'TRUST.md', '.gitignore'):
            assert (ROOT / path).exists(), path


def test_licence_notice_not_distributed():
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert '[NOTICE](NOTICE)' not in text
    assert '[LICENSE](LICENSE)' not in text
    assert 'Licensed under the Apache License' not in text
    assert 'no open-source licence is granted yet' in text.lower()


def test_recovery_and_gate_contract():
    text = (ROOT / 'core' / 'flow.md').read_text(encoding='utf-8')
    for phrase in (
        'rotating models under the cost policy',
        'notify Muse of usage hits',
        "resume interruptions from STATE's Next",
        "Muse confirms the goal from the owner's verbatim words",
        'must not self-confirm',
        'requires each of the seven sections',
        'verify the actual harness by readback',
    ):
        assert phrase in text, phrase


def test_trust_no_network_imports_in_scripts():
    for banned in ('urllib', 'requests', 'socket', 'http.client',
                   'ftplib', 'smtplib'):
        pattern = re.compile(rf'^\s*(import|from)\s+{re.escape(banned)}\b',
                             re.M)
        for script in sorted((ROOT / 'scripts').glob('*.py')):
            assert not pattern.search(
                script.read_text(encoding='utf-8-sig')), banned


def test_rulebook_goal_and_gsd():
    rules = (
        'AGENTS.md', 'core/flow.md', 'core/roles.md',
        'skills/factory/SKILL.md', 'docs/reading-map.md', 'optional/pi/README.md',
    )
    goal_rule = (
        "Muse confirms the goal from the owner's verbatim words; "
        "agents below Muse must not self-confirm."
    )
    for name in rules:
        text = (ROOT / name).read_text(encoding='utf-8')
        assert goal_rule in text, name
        assert 'owner-run' not in text.lower(), name
    flow = (ROOT / 'core' / 'flow.md').read_text(encoding='utf-8')
    roles = (ROOT / 'core' / 'roles.md').read_text(encoding='utf-8')
    assert 'never GSD-lite' in flow
    assert 'never GSD-lite' in roles


def test_every_job_stations_fenced_in_muse_and_flow():
    phrases = ('confirm-goal', 'predispatch', 'never builds itself',
               'close-check')
    for name in ('docs/muse.md', 'core/flow.md'):
        text = (ROOT / name).read_text(encoding='utf-8')
        for phrase in phrases:
            assert phrase in text, f'{name}: {phrase}'


def test_role_identity_fence_in_first_nonempty_lines():
    phrases = ('You are Muse, the supervisor',
               'You are not the builder and not the orchestrator')
    for name in ('docs/muse.md', 'AGENTS.md'):
        lines = [line for line in
                 (ROOT / name).read_text(encoding='utf-8').splitlines()
                 if line.strip()]
        head = '\n'.join(lines[:6])
        for phrase in phrases:
            assert phrase in head, f'{name}: {phrase}'


GATE_SCOPE = ('core/', 'docs/', 'AGENTS.md', 'TRUST.md', 'skills/',
              'adapter/config.example.yaml')


def _scope_files():
    files = []
    for item in GATE_SCOPE:
        path = ROOT / item
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob('*') if p.is_file()))
        elif path.is_file():
            files.append(path)
    return files


def test_no_probe_first_or_cut_keep_in_scope():
    hits = [str(f.relative_to(ROOT)) for f in _scope_files()
            if 'probe-first' in f.read_text(encoding='utf-8')
            or 'cut/keep' in f.read_text(encoding='utf-8')]
    assert not hits, 'contradicting phrases remain: ' + ', '.join(hits)


def test_locks_registry():
    locks = ROOT / 'core' / 'locks.md'
    assert locks.exists()
    low = locks.read_text(encoding='utf-8').lower()
    for phrase in ('free-only', '2 attempts', 'step-12',
                   'never a builder harness', 'mandatory execution-only',
                   'cost lock', 'recorded muse decision'):
        assert phrase in low, phrase
    assert 'qwen' not in low
    assert 'orchestrator_models' not in low
    assert 'single_lane_models' not in low


def test_config_gsd_mandatory_and_no_forced_model():
    text = (ROOT / 'adapter' / 'config.example.yaml').read_text(encoding='utf-8')
    assert 'gsd: mandatory-execution-only' in text
    assert 'model:' not in text
    assert 'qwen' not in text.lower()
    assert 'favorites:' not in text
    assert 'skill: fable-loop' in text
    assert 'probe-first' not in text


def test_flow_gsd_home_unchanged_and_no_serial_dispatch():
    text = (ROOT / 'core' / 'flow.md').read_text(encoding='utf-8')
    assert '`%USERPROFILE%\\.gsd` unchanged' in text
    assert 'one package at a time' not in text
