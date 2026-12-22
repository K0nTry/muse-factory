"""docs/plugin-contract.md names only commands that exist in scripts/."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "plugin-contract.md").read_text(encoding="utf-8")
ROWS = [l for l in DOC.splitlines() if l.startswith("| `")]


def test_every_named_script_exists():
    names = {m for r in ROWS for m in re.findall(r"scripts/(\w+\.py)", r)}
    assert names
    missing = sorted(n for n in names if not (ROOT / "scripts" / n).is_file())
    assert not missing, missing


def test_board_subcommands_are_real():
    row = next(r for r in ROWS if "scripts/board.py" in r.split("|")[2])
    named = set(re.search(r"\{([^}]*)\}", row.split("|")[3]).group(1).split(","))
    out = subprocess.run([sys.executable, "scripts/board.py", "--help"], cwd=ROOT,
                         capture_output=True, text=True).stdout
    real = set(re.search(r"\{([^}]*)\}", out).group(1).split(","))
    assert not named - real, sorted(named - real)


def test_reissue_is_absent():
    assert "reissue" not in DOC
    assert "attempt-exception" not in DOC
    assert "attempt_exception" not in DOC


def test_escalation_and_usage_truth():
    low = DOC.lower()
    assert "escalates" in low and "recorded muse decision" in low
    assert "checkedat" in low and "--json" in low
    assert "15 minutes" in low


def test_no_hard_coded_suite_count_in_release_checklist():
    text = (ROOT / "docs" / "release-checklist.md").read_text(encoding="utf-8")
    assert not re.search(r"\d+ passed", text)
    assert "python -m pytest -q" in text
