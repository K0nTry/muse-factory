import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evidence_card import main


def make_return(status="PASS", checks=("- C-01: PASS cmd exit=0",
                                       "- C-02: PASS cmd exit=0",
                                       "- C-03: PASS cmd exit=0"),
                files=("scripts/evidence_card.py", "tests/test_evidence_card.py"),
                notes="looks good", gate_exit="0", attempt="1 of 2"):
    lines = [
        "# Return WP-01",
        f"STATUS: {status}",
    ]
    if attempt is not None:
        lines.append(f"Attempt: {attempt}")
    lines += ["Gate: python -m pytest -q tests/test_x.py"]
    if gate_exit is not None:
        lines.append(f"exit={gate_exit}")
    lines += ["Checks:", *checks, "Files:", *[f"- {p}" for p in files]]
    if notes is not None:
        lines.append(f"Notes: {notes}")
    return "\n".join(lines) + "\n"


def run_card(tmp_path, text, *extra):
    report = tmp_path / "return.md"
    report.write_text(text, encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(report), *extra])
    return code, out.getvalue(), err.getvalue()


def test_pass_card(tmp_path):
    code, card, _ = run_card(tmp_path, make_return())
    assert code == 0
    assert "# Evidence Card - WP-01" in card
    assert "Verdict: PASS" in card
    assert "Gate: python -m pytest -q tests/test_x.py (exit 0)" in card
    assert "Checks: 3 passed, 0 failed" in card
    assert "Files changed: 2" in card
    assert "- scripts/evidence_card.py" in card
    assert "- tests/test_evidence_card.py" in card
    assert "Attempts: 1 of 2" in card
    assert "Notes: looks good" in card
    assert ("Redacted for sharing: secrets and personal paths removed. "
            "Verify against the original Return/gate output.") in card
    assert len(card.splitlines()) <= 35


def test_fail_status(tmp_path):
    code, card, _ = run_card(tmp_path, make_return(status="FAIL", gate_exit="1"))
    assert code == 0
    assert "Verdict: FAIL" in card
    assert "(exit 1)" in card


def test_redaction(tmp_path):
    notes = r"see C:\Users\SomeUser\path token=abc123fake done"  # secret-scan: allow
    code, card, _ = run_card(tmp_path, make_return(notes=notes))
    assert code == 0
    assert "abc123fake" not in card
    assert "SomeUser" not in card
    assert r"C:\Users\SomeUser\path" not in card
    assert "[redacted]" in card


def test_missing_file_exit2(tmp_path):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = main([str(tmp_path / "nope.md")])
    assert code == 2
    assert "error" in err.getvalue()


def test_no_status_exit2(tmp_path):
    code, card, err = run_card(tmp_path, "# Return WP-01\nno status here\n")
    assert code == 2
    assert card == ""
    assert "error" in err


def test_out_and_unknowns(tmp_path):
    text = make_return(checks=(), files=("a.py",), notes=None,
                       gate_exit=None, attempt=None)
    out_file = tmp_path / "card.md"
    code, card, _ = run_card(tmp_path, text, "--out", str(out_file))
    assert code == 0
    assert out_file.read_text(encoding="utf-8") == card
    assert "Checks: none listed" in card
    assert "(exit unknown)" in card
    assert "Attempts: unknown" in card
    assert "Notes: none" in card


def test_ticket_verdict_comes_from_return_check(tmp_path):
    """--ticket makes return_check decide the verdict, not the card structure."""
    ticket = tmp_path / "ticket.md"
    ticket.write_text(
        "# WP-00: example\nMilestone: M1\nMay touch:\n"
        "- scripts/return_check.py\nChecks:\n- C-01: the gate exits 0\n"
        "Gate: python -m pytest -q tests/test_core.py\n", encoding="utf-8")

    def make_good(skills):
        return "\n".join([
            "# Return WP-00", "STATUS: PASS", "Attempt: 1 of 2",
            "Identity: branch=work/factory-v1 base=" + "1" * 40 + " head=" + "2" * 40,
            f"Skills: unlazy=loaded ponytail=lite {skills}",
            "Commits:", "- " + "2" * 40 + " WP-00 task 1: example",
            "Gate: python -m pytest -q tests/test_core.py", "exit=0", "4 passed in 0.20s",
            "Checks:", "- C-01: PASS python -m pytest -q tests/test_core.py exit=0",
            "Files:", "- scripts/return_check.py", "UNCHECKED: none", "Notes: example fixture.",
        ]) + "\n"

    # Structurally PASS, but return_check REJECTs gsd=lite.
    structurally_ok = make_good("gsd=lite")
    code, card, _ = run_card(tmp_path, structurally_ok)
    assert code == 0
    assert "Verdict: PASS" in card

    _, card, _ = run_card(tmp_path, structurally_ok, "--ticket", str(ticket))
    assert "Verdict: FAIL" in card
    assert "Verdict: PASS" not in card

    _, card, _ = run_card(tmp_path, make_good("gsd=core"), "--ticket", str(ticket))
    assert "Verdict: PASS" in card
