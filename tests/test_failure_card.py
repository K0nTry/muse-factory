"""Failure Card tests: three fields, required fields, redaction."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from failure_card import redact

SCRIPT = ROOT / "scripts" / "failure_card.py"
ARGS = [
    "--title", "Gate failed",
    "--failed", "base exit=1",
    "--now", "Run the gate again",
    "--help", "Ask Muse to rerun",
]
# Built by concatenation so this file does not contain a literal PEM marker.
PEM_BEGIN = "-----BEGIN " + "PRIVATE KEY-----"
PEM_END = "-----END " + "PRIVATE KEY-----"


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def test_card_renders_three_fields_and_fence(tmp_path):
    out = tmp_path / "card.md"
    result = _run(*ARGS, "--out", str(out))
    assert result.returncode == 0, result.stderr
    text = result.stdout
    assert "## 1. What failed" in text
    assert "## 2. What you do now" in text
    assert "## 3. Copy this if you want help" in text
    assert text.count("```") == 2
    assert "base exit=1" in text
    assert out.read_text(encoding="utf-8") == text


def test_missing_or_empty_field_exit_2():
    missing = _run(*ARGS[:-2])
    assert missing.returncode == 2
    assert "usage" in missing.stderr.lower()
    empty = _run("--title", "T", "--failed", "F", "--now", "  ", "--help", "H")
    assert empty.returncode == 2
    assert "usage" in empty.stderr.lower()
    assert empty.stdout == ""


def test_redacts_fake_secrets():
    text = redact("\n".join([  # secret-scan: allow
        "token=abc123fake",  # secret-scan: allow
        "api_key: abc123fake",  # secret-scan: allow
        "Authorization: Bearer abc123fake",  # secret-scan: allow
        "password = 'abc123fake'",  # secret-scan: allow
        "client_secret=abc123fake",  # secret-scan: allow
    ]))
    assert "abc123fake" not in text
    assert text.count("[redacted]") == 5
    assert "token=[redacted]" in text  # secret-scan: allow
    assert "api_key: [redacted]" in text  # secret-scan: allow
    assert "client_secret=[redacted]" in text  # secret-scan: allow


def test_redacts_pem_block():
    text = redact("before\n" + PEM_BEGIN + "\nRkFLRQ==\n" + PEM_END + "\nafter")
    assert "RkFLRQ" not in text
    assert "PRIVATE KEY" not in text
    assert text == "before\n[redacted]\nafter"


def test_redacts_windows_user_path():
    text = redact(r"C:\Users\SomeUser\Desktop\factory-repo\file.txt")
    assert text == r"~\Desktop\factory-repo\file.txt"
    assert "SomeUser" not in text


def test_card_redacts_all_fields_in_stdout_and_file(tmp_path):
    out = tmp_path / "card.md"
    result = _run(
        "--title", "token=abc123fake",  # secret-scan: allow
        "--failed", r"C:\Users\SomeUser\secret.txt missing",
        "--now", "secret=abc123fake",  # secret-scan: allow
        "--help", "Authorization: Bearer abc123fake",  # secret-scan: allow
        "--out", str(out),
    )
    assert result.returncode == 0
    for text in (result.stdout, out.read_text(encoding="utf-8")):
        assert "abc123fake" not in text
        assert "SomeUser" not in text
        assert "C:" + "\\Users" not in text
        assert "[redacted]" in text
        assert "secret.txt missing" in text
