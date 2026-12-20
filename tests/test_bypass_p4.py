"""Phase 4 judge bypass tests.

These tests define the expected post-fix behavior. On the unfixed base they
FAIL (red) for the bypass reason stated in each test name/docstring.
"""
import importlib.util
import io
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


evidence_card = _load("p4_evidence_card", "evidence_card.py")
failure_card = _load("p4_failure_card", "failure_card.py")
lifecycle = _load("p4_lifecycle", "lifecycle.py")
setup = _load("p4_setup", "setup.py")


def _run_script(script, *args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd,
    )


def _make_return(status="PASS", checks=("- C-01: PASS cmd exit=0",),
                 files=("scripts/x.py",), notes="ok", gate_exit="0", attempt="1 of 2"):
    lines = [f"# Return WP-01", f"STATUS: {status}"]
    if attempt is not None:
        lines.append(f"Attempt: {attempt}")
    lines += ["Gate: python -m pytest -q tests/test_x.py"]
    if gate_exit is not None:
        lines.append(f"exit={gate_exit}")
    lines += ["Checks:", *checks, "Files:", *[f"- {p}" for p in files]]
    if notes is not None:
        lines.append(f"Notes: {notes}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 4A: evidence_card verdict must come from return_check
# ---------------------------------------------------------------------------

def test_4a_evidence_card_rejects_return_that_claims_pass_but_gate_failed(tmp_path):
    """A Return whose text says STATUS: PASS but gate/check evidence is failing
    must produce a FAIL evidence card (today evidence_card trusts the text)."""
    bad = _make_return(status="PASS", gate_exit="1",
                       checks=("- C-01: FAIL cmd exit=1",))
    report = tmp_path / "return.md"
    report.write_text(bad, encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    try:
        sys.stdout, sys.stderr = out, err
        code = evidence_card.main([str(report)])
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    card = out.getvalue()
    assert code == 0
    assert "Verdict: FAIL" in card
    assert "Verdict: PASS" not in card


def test_4a_evidence_card_rejects_pass_with_no_passing_checks(tmp_path):
    """STATUS: PASS with no actual PASS check evidence must not yield PASS card."""
    bad = _make_return(status="PASS", gate_exit="0",
                       checks=("- C-01: FAIL cmd exit=1",))
    report = tmp_path / "return.md"
    report.write_text(bad, encoding="utf-8")
    out = io.StringIO()
    old_out = sys.stdout
    try:
        sys.stdout = out
        evidence_card.main([str(report)])
    finally:
        sys.stdout = old_out
    card = out.getvalue()
    assert "Verdict: FAIL" in card
    assert "Verdict: PASS" not in card


# ---------------------------------------------------------------------------
# 4B: shared secret patterns / whole-value placeholder rule
# ---------------------------------------------------------------------------

def test_4b_secret_scan_flags_placeholder_substring_values(tmp_path):
    """Values containing a placeholder word but not equal to it are real leaks.
    Base scanner skips them because is_placeholder() matches substrings."""
    # 8 forms that escape today (keyword matches but placeholder substring skips)
    forms = [
        'password = "my-example-password-123"',
        'api_key = "test-but-real-looking-key-9999"',
        'token = "fake-but-actually-leaked-value"',
        'secret = "dummy-but-live-credential-1"',
        'client_secret = "sample-real-credential-12345"',
        'auth_token = "changeme-to-real-token-abc"',
        'access_key = "your-prod-access-key-12345"',
        'apikey = "redacted-nope-real-key-12345"',
    ]
    leaks = tmp_path / "leaks.txt"
    leaks.write_text("\n".join(forms) + "\n", encoding="utf-8")
    r = _run_script("secret_scan.py", str(leaks))
    output = r.stdout + r.stderr
    assert r.returncode != 0, output
    # every form must be caught
    flagged = [line for line in output.splitlines() if ": generic_assignment" in line]
    assert len(flagged) >= 8, output


def test_4b_secret_scan_catches_bearer_and_auth_header_forms(tmp_path):
    """Bearer tokens / Authorization header forms escape the base scanner."""
    forms = [
        "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.sig",
        "authorization: Bearer abcdefghijklmnopqrstuvwx123456",
    ]
    leaks = tmp_path / "auth.txt"
    leaks.write_text("\n".join(forms) + "\n", encoding="utf-8")
    r = _run_script("secret_scan.py", str(leaks))
    output = r.stdout + r.stderr
    assert r.returncode != 0, output
    # must not leak the actual token values
    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in output


def test_4b_secret_scan_whole_value_placeholder_still_allowed(tmp_path):
    """A value that IS exactly a placeholder should not be flagged."""
    content = (
        'password = "example"\n'
        'api_key = "changeme"\n'
        'token = "<YOUR_TOKEN_HERE>"\n'
    )
    clean = tmp_path / "clean.txt"
    clean.write_text(content, encoding="utf-8")
    r = _run_script("secret_scan.py", str(clean))
    assert r.returncode == 0, r.stdout + r.stderr


def test_4b_failure_card_redacts_posix_home_and_email():
    """failure_card must redact POSIX home paths, usernames and emails."""
    text = "see /home/alice/project/secret.txt and /Users/bob/notes.md contact alice@example.com"
    red = failure_card.redact(text)
    assert "alice" not in red
    assert "bob" not in red
    assert "example.com" not in red
    assert "/home/alice" not in red
    assert "/Users/bob" not in red


def test_4b_failure_card_redacts_bearer_token():
    """Standalone Bearer tokens must be redacted (not only key=value forms)."""
    text = "Authorization: Bearer sk-live-abc123def456ghi789"
    red = failure_card.redact(text)
    assert "abc123def456ghi789" not in red
    assert "[redacted]" in red.lower() or "~" in red


# ---------------------------------------------------------------------------
# 4C: init_project strict job name + proof_check FAIL exit
# ---------------------------------------------------------------------------

def test_4c_init_job_rejects_path_traversal(tmp_path):
    """Job name must not escape runs/; '..\\..\\x' must be refused with no write."""
    target = tmp_path / "proj"
    target.mkdir()
    r = _run_script("init_project.py", "init-job", str(target), "..\\..\\escaped")
    assert r.returncode != 0, r.stdout + r.stderr
    # nothing must be written outside target/runs
    escaped = tmp_path / "escaped"
    assert not escaped.exists()
    # and not inside target in a weird place either beyond runs
    assert not (target / "escaped").exists()


def test_4c_init_job_rejects_absolute_path(tmp_path):
    """Absolute job path must be refused with no file written."""
    target = tmp_path / "proj"
    target.mkdir()
    abs_job = str((tmp_path / "absjob").resolve())
    r = _run_script("init_project.py", "init-job", str(target), abs_job)
    assert r.returncode != 0, r.stdout + r.stderr
    assert not (tmp_path / "absjob").exists()


def test_4c_proof_check_fail_result_exits_1(tmp_path):
    """A proof result that is FAIL must exit 1 (today exits 0)."""
    csvp = tmp_path / "wakeup.csv"
    rows = ["setup,kind,injected_at,notified_at,timely,route,note"]
    # 18/20 timely => VERDICT FAIL per existing rules
    for i in range(20):
        timely = "yes" if i < 18 else "no"
        rows.append(f"A,finish,2026-12-15T10:{i:02d}:00Z,2026-12-15T10:{i:02d}:30Z,{timely},notify,fake")
    csvp.write_text("\n".join(rows) + "\n", encoding="utf-8")
    r = _run_script("proof_check.py", "wakeup", str(csvp), "--expect", "20")
    out = r.stdout + r.stderr
    assert "VERDICT FAIL" in out
    assert r.returncode == 1, f"expected exit 1 on FAIL verdict, got {r.returncode}: {out}"


# ---------------------------------------------------------------------------
# 4D: lifecycle dated backups + setup broken temp resilience
# ---------------------------------------------------------------------------

def _make_lifecycle_root(tmp_path):
    root = tmp_path / "factory"
    adapter = root / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "config.example.yaml").write_text("example config\n", encoding="utf-8")
    (adapter / "config.yaml").write_text("v1\n", encoding="utf-8")
    setup_py = root / "scripts" / "setup.py"
    setup_py.parent.mkdir(parents=True, exist_ok=True)
    setup_py.write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    return root


def test_4d_lifecycle_dated_backups_preserve_original_across_updates(tmp_path):
    """update -> change -> update -> rollback must lose nothing (v1 and v3)."""
    root = _make_lifecycle_root(tmp_path)
    cfg = root / "adapter" / "config.yaml"
    v1 = cfg.read_text(encoding="utf-8")
    r1 = _run_script("lifecycle.py", "--root", str(root), "update")
    assert r1.returncode == 0, r1.stdout + r1.stderr
    cfg.write_text("v2\n", encoding="utf-8")
    r2 = _run_script("lifecycle.py", "--root", str(root), "update")
    assert r2.returncode == 0, r2.stdout + r2.stderr
    cfg.write_text("v3\n", encoding="utf-8")
    r3 = _run_script("lifecycle.py", "--root", str(root), "rollback")
    assert r3.returncode == 0, r3.stdout + r3.stderr
    adapter_texts = {p.name: p.read_text(encoding="utf-8")
                     for p in (root / "adapter").iterdir() if p.is_file()}
    all_text = "\n".join(adapter_texts.values())
    assert v1 in all_text, f"original v1 lost; adapter={list(adapter_texts.keys())}"
    assert "v3\n" in all_text, f"current v3 lost before rollback; adapter={list(adapter_texts.keys())}"


def test_4d_lifecycle_rollback_saves_current_before_restore(tmp_path):
    """Rollback must save the current config before overwriting it."""
    root = _make_lifecycle_root(tmp_path)
    cfg = root / "adapter" / "config.yaml"
    # create a backup of v1
    r1 = _run_script("lifecycle.py", "--root", str(root), "update")
    assert r1.returncode == 0, r1.stdout + r1.stderr
    # now change to v2 and rollback
    cfg.write_text("v2\n", encoding="utf-8")
    r2 = _run_script("lifecycle.py", "--root", str(root), "rollback")
    assert r2.returncode == 0, r2.stdout + r2.stderr
    adapter_texts = {p.name: p.read_text(encoding="utf-8")
                     for p in (root / "adapter").iterdir() if p.is_file()}
    all_text = "\n".join(adapter_texts.values())
    assert "v2\n" in all_text, f"pre-rollback config lost; adapter={list(adapter_texts.keys())}"


def test_4d_setup_broken_shared_temp_does_not_break_call_test(tmp_path, monkeypatch):
    """A broken shared temp dir must not break setup's test runner."""
    def broken_tmpdir(*a, **k):
        raise OSError("broken temp")
    monkeypatch.setattr(setup.tempfile, "TemporaryDirectory", broken_tmpdir)

    seen = {}

    def sample(tmp_path):
        p = tmp_path / "x.txt"
        p.write_text("ok", encoding="utf-8")
        seen["ok"] = p.read_text(encoding="utf-8")

    # On base this raises OSError because TemporaryDirectory is broken.
    # Fixed behavior: call_test falls back to a fresh temp dir and still runs.
    setup.call_test(sample)
    assert seen.get("ok") == "ok"
