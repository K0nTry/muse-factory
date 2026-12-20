"""Setup tests: folder refusals, skills check and test discovery."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("factory_setup", ROOT / "scripts" / "setup.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _skills_home(home, codex_text):
    _write(home / ".claude" / "skills" / "fable-loop" / "SKILL.md", "loop")
    _write(home / ".claude" / "skills" / "fable-method" / "SKILL.md", "method")
    _write(home / ".codex" / "skills" / "fable-loop" / "SKILL.md", codex_text)


def test_onedrive_refused(tmp_path):
    root = tmp_path / "OneDrive" / "factory"
    (root / ".git").mkdir(parents=True)
    problems = []
    setup.check_location(root, problems)
    assert any("OneDrive" in problem for problem in problems)
    assert all("git clone" not in problem for problem in problems)


def test_not_git_clone_refused(tmp_path):
    problems = []
    setup.check_location(tmp_path / "factory", problems)
    assert any("git clone" in problem and "zip" in problem for problem in problems)


def test_skills_found(tmp_path):
    _skills_home(tmp_path, "loop")
    problems = []
    setup.check_skills(tmp_path, problems)
    assert problems == []


def test_skills_missing(tmp_path):
    problems = []
    setup.check_skills(tmp_path, problems)
    assert len(problems) == 3
    assert all("βήμα 7" in problem for problem in problems)
    assert any("fable-method" in problem for problem in problems)


def test_codex_hash_mismatch(tmp_path):
    _skills_home(tmp_path, "different")
    problems = []
    setup.check_skills(tmp_path, problems)
    assert len(problems) == 1
    assert "SHA-256" in problems[0]


def test_fresh_tmpdir_survives_broken_temporary_directory(monkeypatch):
    def broken_tmpdir(*a, **k):
        raise OSError("broken temp")
    monkeypatch.setattr(setup.tempfile, "TemporaryDirectory", broken_tmpdir)
    with setup._fresh_tmpdir() as tmp:
        (tmp / "x.txt").write_text("ok", encoding="utf-8")
        assert (tmp / "x.txt").read_text(encoding="utf-8") == "ok"


def test_discovers_all_test_files():
    expected = sorted((ROOT / "tests").glob("test_*.py"))
    assert setup.discover_test_files() == expected
    assert any(path.name == "test_setup.py" for path in expected)
