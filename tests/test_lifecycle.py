"""Lifecycle tests: deps disclosure, backup/rollback, uninstall scope."""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("factory_lifecycle", ROOT / "scripts" / "lifecycle.py")
lifecycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifecycle)

EXAMPLE = "example config\n"
CONFIG = "real config\n"


def _make_root(tmp_path):
    root = tmp_path / "factory"
    adapter = root / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "config.example.yaml").write_text(EXAMPLE, encoding="utf-8")
    (adapter / "config.yaml").write_text(CONFIG, encoding="utf-8")
    return root


def _cli(root, *args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "lifecycle.py"), "--root", str(root), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def test_deps_exit0_mentions_python_stdlib_git(tmp_path):
    result = _cli(_make_root(tmp_path), "deps")
    assert result.returncode == 0
    assert "Python" in result.stdout
    assert "standard library" in result.stdout.lower()
    assert "git" in result.stdout.lower()


def test_backup_creates_identical_bak(tmp_path):
    root = _make_root(tmp_path)
    bak = lifecycle.backup_config(root)
    assert bak == root / "adapter" / "config.yaml.bak"
    assert bak.read_text(encoding="utf-8") == CONFIG


def test_backup_keeps_a_dated_copy_per_backup(tmp_path):
    root = _make_root(tmp_path)
    first = lifecycle.backup_config(root)
    second = lifecycle.backup_config(root)
    dated = sorted((root / "adapter").glob("config.yaml.bak-*"))
    assert first == second == root / "adapter" / "config.yaml.bak"
    assert len(dated) == 2
    assert all(p.read_text(encoding="utf-8") == CONFIG for p in dated)


def test_rollback_preserves_current_config_as_dated_copy(tmp_path):
    root = _make_root(tmp_path)
    lifecycle.backup_config(root)
    (root / "adapter" / "config.yaml").write_text("modified\n", encoding="utf-8")
    assert lifecycle.restore_config(root)
    dated_texts = [p.read_text(encoding="utf-8")
                   for p in (root / "adapter").glob("config.yaml.bak-*")]
    assert "modified\n" in dated_texts
    assert (root / "adapter" / "config.yaml.bak").read_text(encoding="utf-8") == CONFIG


def test_rollback_restores_modified_config(tmp_path):
    root = _make_root(tmp_path)
    lifecycle.backup_config(root)
    (root / "adapter" / "config.yaml").write_text("modified\n", encoding="utf-8")
    result = _cli(root, "rollback")
    assert result.returncode == 0
    assert "rolled back" in result.stdout
    assert (root / "adapter" / "config.yaml").read_text(encoding="utf-8") == CONFIG


def test_rollback_without_bak_exit2_untouched(tmp_path):
    root = _make_root(tmp_path)
    result = _cli(root, "rollback")
    assert result.returncode == 2
    assert (root / "adapter" / "config.yaml").read_text(encoding="utf-8") == CONFIG
    assert not (root / "adapter" / "config.yaml.bak").exists()


def test_uninstall_dry_run_keeps_files(tmp_path):
    root = _make_root(tmp_path)
    lifecycle.backup_config(root)
    result = _cli(root, "uninstall", "--dry-run")
    assert result.returncode == 0
    assert "would remove" in result.stdout
    assert (root / "adapter" / "config.yaml").exists()
    assert (root / "adapter" / "config.yaml.bak").exists()


def test_uninstall_real_removes_only_its_targets(tmp_path):
    root = _make_root(tmp_path)
    lifecycle.backup_config(root)
    runs_file = root / "runs" / "job1" / "STATE.md"
    runs_file.parent.mkdir(parents=True)
    runs_file.write_text("job state\n", encoding="utf-8")
    result = _cli(root, "uninstall")
    assert result.returncode == 0
    assert not (root / "adapter" / "config.yaml").exists()
    assert not (root / "adapter" / "config.yaml.bak").exists()
    assert (root / "adapter" / "config.example.yaml").read_text(encoding="utf-8") == EXAMPLE
    assert runs_file.read_text(encoding="utf-8") == "job state\n"


def test_install_missing_setup_exit2(tmp_path):
    root = _make_root(tmp_path)  # no scripts/setup.py under this root
    result = _cli(root, "install")
    assert result.returncode == 2
    assert "setup" in (result.stdout + result.stderr).lower()
