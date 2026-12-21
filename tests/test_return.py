import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from return_check import check, main
from ticket_lint import canonical_rules

TEMPLATE = (ROOT / "templates" / "return.md").read_text(encoding="utf-8")
TICKET = """# WP-00: example
Milestone: M1
May touch:
- scripts/return_check.py
- tests/test_return.py
Checks:
- C-01: the gate exits 0
Gate: python -m pytest -q tests/test_core.py
"""


def make_return(base="1" * 40, head="2" * 40, files=("scripts/return_check.py",), status="PASS"):
    lines = [
        "# Return WP-00",
        f"STATUS: {status}",
        "Attempt: 1 of 2",
        f"Identity: branch=work/factory-v1 base={base} head={head}",
        "Skills: unlazy=loaded ponytail=lite gsd=core",
        "Commits:",
        f"- {head} WP-00 task 1: example",
        "Gate: python -m pytest -q tests/test_core.py",
        "exit=0",
        "4 passed in 0.20s",
        "Checks:",
        "- C-01: PASS python -m pytest -q tests/test_core.py exit=0",
        "Files:",
        *[f"- {path}" for path in files],
        "UNCHECKED: none",
        "Notes: example fixture.",
    ]
    return "\n".join(lines) + "\n"


GOOD = make_return()
CANONICAL_TICKET = TICKET + canonical_rules() + "\n"


def test_accept():
    assert check(TICKET, GOOD) == ("ACCEPT", [])
    assert check(TICKET, GOOD, ["scripts/return_check.py"]) == ("ACCEPT", [])


def test_canonical_accepts_named_gsd_core_with_session():
    named = GOOD.replace("gsd=core", "gsd=core:gsd-execute-phase session=sess_fixture01")
    assert check(CANONICAL_TICKET, named) == ("ACCEPT", [])


def test_canonical_rejects_gsd_declaration_without_session():
    # WP-03: the gsd= declaration alone is not proof; session evidence is required.
    named = GOOD.replace("gsd=core", "gsd=core:gsd-execute-phase")
    verdict, reasons = check(CANONICAL_TICKET, named)
    assert verdict == "REJECT"
    assert reasons == ["GSD session evidence missing: lane stop"]


def test_canonical_honest_fail_needs_no_session_evidence():
    named = make_return(status="FAIL").replace("gsd=core", "gsd=core:gsd-execute-phase")
    assert check(CANONICAL_TICKET, named) == ("HONEST_FAIL", [])


def test_board_accept_requires_recorded_gsd_trace(tmp_path):
    # WP-03: board accept demands the recorded session trace, not the declaration.
    import board
    ticket = tmp_path / "tickets" / "WP-09.md"
    ticket.parent.mkdir(parents=True)
    ticket.write_text(CANONICAL_TICKET, encoding="utf-8")
    reason = board._gsd_trace_missing_reason(tmp_path, "WP-09", ticket)
    assert reason is not None and "gsd-load-WP-09.txt" in reason
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "gsd-load-WP-09.txt").write_text(
        "GSD PROVEN skill=gsd-fast path=C:/work/skills/gsd-fast/SKILL.md\n",
        encoding="utf-8")
    assert board._gsd_trace_missing_reason(tmp_path, "WP-09", ticket) is None
    # A non-canonical (non-builder) ticket is owned by return_check, not by the trace door.
    ticket.write_text(TICKET, encoding="utf-8")
    assert board._gsd_trace_missing_reason(tmp_path, "WP-09", ticket) is None


def test_canonical_rejects_gsd_lite():
    verdict, reasons = check(CANONICAL_TICKET, GOOD.replace("gsd=core", "gsd=lite"))
    assert verdict == "REJECT"
    assert reasons == ["GSD-lite forbidden: lane stop"]


def test_canonical_rejects_unnamed_gsd_core():
    verdict, reasons = check(CANONICAL_TICKET, GOOD)
    assert verdict == "REJECT"
    assert reasons == ["GSD load proof missing: lane stop"]


def test_non_canonical_keeps_skills_behavior():
    # Phase 1 (B5): gsd=lite is rejected in the builder lane regardless of Rules.
    verdict, reasons = check(TICKET, GOOD.replace("gsd=core", "gsd=lite"))
    assert verdict == "REJECT"
    assert reasons == ["GSD-lite forbidden: lane stop"]


def test_missing_field():
    verdict, reasons = check(TICKET, GOOD.replace("UNCHECKED: none\n", ""))
    assert verdict == "REJECT"
    assert any("UNCHECKED" in reason for reason in reasons)


def test_repeated_field():
    verdict, reasons = check(TICKET, GOOD.replace("Notes: example fixture.",
                                                  "Notes: one.\nNotes: two."))
    assert verdict == "REJECT"
    assert any("Repeated" in reason for reason in reasons)


def test_empty_field():
    verdict, reasons = check(TICKET, GOOD.replace("Attempt: 1 of 2", "Attempt:"))
    assert verdict == "REJECT"
    assert any("Empty" in reason for reason in reasons)


def test_template_notes_exactly_once():
    notes_lines = [line for line in TEMPLATE.splitlines() if line.startswith("Notes:")]
    assert len(notes_lines) == 1
    assert "exactly one field, written once (never repeat this label)" in notes_lines[0]
    assert "at most 5 lines" in notes_lines[0]
    assert TEMPLATE.strip().splitlines()[-1].startswith("Notes:")


def test_raw_template():
    assert check(TICKET, TEMPLATE)[0] == "REJECT"
    verdict, reasons = check(TICKET, GOOD.replace(
        "Notes: example fixture.",
        "Notes: <exactly one field, written once (never repeat this label); at most 5 lines>"))
    assert verdict == "REJECT"
    assert any("<exactly one field, written once (never repeat this label); at most 5 lines>"
               in reason for reason in reasons)


def test_unchecked():
    verdict, reasons = check(TICKET, GOOD.replace("UNCHECKED: none", "UNCHECKED: one manual step"))
    assert verdict == "REJECT"
    assert any("UNCHECKED" in reason for reason in reasons)


def test_scope():
    verdict, reasons = check(TICKET, make_return(files=("scripts/return_check.py", "docs/other.md")))
    assert verdict == "REJECT"
    assert reasons[0].startswith("SCOPE:")


def test_files_mismatch(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=test",
           "-c", "user.email=" + "test" + "@" + "example.invalid", "-c", "commit.gpgsign=false"]

    def run(*args):
        subprocess.run(git + list(args), check=True, capture_output=True)

    run("init", "-q")
    (repo / "first.txt").write_text("1", encoding="utf-8")
    run("add", "first.txt")
    run("commit", "-q", "-m", "one")
    base = subprocess.check_output(git + ["rev-parse", "HEAD"], encoding="utf-8").strip()
    greek = "αρχείο.txt"
    (repo / greek).write_text("2", encoding="utf-8")
    run("add", greek)
    run("commit", "-q", "-m", "two")
    head = subprocess.check_output(git + ["rev-parse", "HEAD"], encoding="utf-8").strip()
    ticket = tmp_path / "ticket.md"
    ticket.write_text(TICKET, encoding="utf-8")
    report = tmp_path / "return.md"
    report.write_text(make_return(base, head), encoding="utf-8")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = main([str(ticket), str(report), "--repo", str(repo)])
    printed = output.getvalue()
    assert code == 1
    assert "REJECT" in printed
    assert "FILES:" in printed
    assert greek in printed


def test_honest_fail():
    assert check(TICKET, make_return(status="FAIL")) == ("HONEST_FAIL", [])


def test_incomplete_check():
    verdict, reasons = check(TICKET, GOOD.replace(
        "- C-01: PASS python -m pytest -q tests/test_core.py exit=0", "- C-01: PASS"))
    assert verdict == "REJECT"
    assert any("Incomplete" in reason for reason in reasons)


def test_false_claim_missing_file(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "return_check.py").write_text("# real\n", encoding="utf-8")
    ticket = TICKET.replace("- tests/test_return.py\n",
                            "- tests/test_return.py\n- scripts/never_written.py\n")
    claimed = make_return(files=("scripts/return_check.py", "scripts/never_written.py"))
    verdict, reasons = check(ticket, claimed, base_dir=tmp_path)
    assert verdict == "REJECT"
    assert any("FALSE_CLAIM: claimed file does not exist: scripts/never_written.py" in r
               for r in reasons), reasons
    # Without base_dir the claim is not existence-checked (backward compat).
    assert check(ticket, claimed) == ("ACCEPT", [])
    verdict, reasons = check(ticket, make_return(), base_dir=tmp_path)
    assert (verdict, reasons) == ("ACCEPT", [])


def test_identity_revisions_not_from_notes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=test",
           "-c", "user.email=" + "test" + "@" + "example.invalid", "-c", "commit.gpgsign=false"]

    def run(*args):
        subprocess.run(git + list(args), check=True, capture_output=True)

    run("init", "-q")
    (repo / "scripts").mkdir()
    tracked = repo / "scripts" / "return_check.py"
    tracked.write_text("one", encoding="utf-8")
    run("add", "scripts/return_check.py")
    run("commit", "-q", "-m", "one")
    base = subprocess.check_output(git + ["rev-parse", "HEAD"], encoding="utf-8").strip()
    tracked.write_text("two", encoding="utf-8")
    run("add", "scripts/return_check.py")
    run("commit", "-q", "-m", "two")
    head = subprocess.check_output(git + ["rev-parse", "HEAD"], encoding="utf-8").strip()
    ticket = tmp_path / "ticket.md"
    ticket.write_text(TICKET, encoding="utf-8")
    report = tmp_path / "return.md"
    report.write_text(make_return(base, head).replace(
        "Notes: example fixture.",
        "Notes: probe base=0 head=0 NOT RED ON BASE, CLI exit=1."), encoding="utf-8")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = main([str(ticket), str(report), "--repo", str(repo)])
    assert code == 0
    assert "ACCEPT" in output.getvalue()


FULL_TICKET = '\n'.join([
    '# WP-00: example', 'Goal: the gate exits 0', 'Milestone: M1', 'Lane: builder',
    'May touch:', '- scripts/return_check.py', '- tests/test_return.py',
    'Checks:', '- C-01: the gate exits 0',
    'Gate: python -m pytest -q tests/test_core.py', '']) + '\n'


def test_changed_rules_rejected():
    rules = canonical_rules().splitlines()
    idx = next(i for i, l in enumerate(rules) if l.startswith('Load skills:'))
    ticket = (FULL_TICKET + '\n'.join(rules) + '\n').replace(rules[idx], rules[idx] + '.')
    verdict, reasons = check(ticket, GOOD.replace("gsd=core", "gsd=core:gsd-fast"))
    assert verdict == "REJECT"
    assert any("RULES" in r for r in reasons)


def test_degenerate_identity_rejected():
    report = GOOD.replace("base=" + "1" * 40, "base=HEAD").replace("head=" + "2" * 40, "head=HEAD")
    verdict, reasons = check(TICKET, report)
    assert verdict == "REJECT"
    assert any("degenerate" in r for r in reasons)


def test_gate_block_needs_single_exit_zero():
    verdict, reasons = check(TICKET, GOOD.replace(
        "exit=0\n4 passed in 0.20s",
        "exit=1\n3 failed in 1.20s\nexit=0\n1 passed in 0.30s"))
    assert verdict == "REJECT"
    assert any("Gate block" in r for r in reasons)
    verdict, reasons = check(TICKET, GOOD.replace(
        "- C-01: PASS python -m pytest -q tests/test_core.py exit=0",
        "- C-01: PASS python -m pytest -q tests/test_core.py exit=1"))
    assert verdict == "REJECT"
    assert any("PASS with exit=1" in r for r in reasons)


def test_identity_must_match_dispatch(tmp_path):
    job = tmp_path / "job"
    (job / "tickets").mkdir(parents=True)
    ticket = job / "tickets" / "WP-00.md"
    ticket.write_text(TICKET, encoding="utf-8")
    report = tmp_path / "return.md"
    report.write_text(GOOD, encoding="utf-8")
    events = job / "events.jsonl"
    events.write_text(json.dumps({"type": "dispatched", "wp": "WP-00",
                                  "branch": "work/other", "base": "9" * 40}) + "\n",
                      encoding="utf-8")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = main([str(ticket), str(report)])
    assert code == 1
    assert "IDENTITY" in output.getvalue()
    events.write_text(json.dumps({"type": "dispatched", "wp": "WP-00",
                                  "branch": "work/factory-v1", "base": "1" * 40}) + "\n",
                      encoding="utf-8")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = main([str(ticket), str(report)])
    assert code == 0
    assert "ACCEPT" in output.getvalue()