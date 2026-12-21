"""RP-1: `board.py report` prints one plain page above the technical lines."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import store  # noqa: E402

SEP = "Technical detail for the record:"
HEADER = "| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |"
JARGON = [r"WP-\d", r"\bF\d", r"C-\d", "RED-GREEN", "hash", "exit", "events",
          "DONE", "RUNNING", "BLOCKED"]


def _report(job):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "board.py"), "report", str(job)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")


def _job(tmp_path, intent=True):
    job = tmp_path / "job"
    job.mkdir()
    rows = [HEADER, "|" + " --- |" * 10]
    rows += [f"| WP-{n:02d} | TODO | 1 | none | - | - | 0 | - | - | - |" for n in (1, 2, 3)]
    (job / "BOARD.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    if intent:
        (job / "INTENT.md").write_text(
            "# Intent\n\nR1: a plain report page\nR2: no jargon on it\nR3: old lines stay\n",
            encoding="utf-8")
    store.append(job, {"type": "dispatched", "wp": "WP-01", "model": "m", "ts": "2026-01-01T00:00:00Z"})
    store.append(job, {"type": "accepted", "wp": "WP-01", "ts": "2026-01-01T00:05:00Z"})
    store.append(job, {"type": "dispatched", "wp": "WP-02", "model": "m", "ts": "2026-01-01T00:06:00Z"})
    store.append(job, {"type": "dispatched", "wp": "WP-03", "model": "m", "ts": "2026-01-01T00:07:00Z"})
    store.append(job, {"type": "rejected", "wp": "WP-03", "fcode": "F2", "ts": "2026-01-01T00:08:00Z"})
    return job


def test_plain_page_above_technical_lines(tmp_path):
    proc = _report(_job(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    page, sep, tech = proc.stdout.partition(SEP)
    assert sep, proc.stdout
    for h in ("What was asked", "What is proven", "What is pending"):
        assert h in page
    assert page.index("What was asked") < page.index("What is proven") < page.index("What is pending")
    for r in ("a plain report page", "no jargon on it", "old lines stay"):
        assert r in page
    assert "package 1 of 3" in page.split("What is pending")[0]
    assert "package 2 of 3" in page.split("What is pending")[1]
    for pat in JARGON:
        assert not re.search(pat, page), (pat, page)
    assert "WP-01 status=DONE" in tech and "WP-03 status=RUNNING" in tech and "F2" in tech


def test_missing_intent_says_not_recorded(tmp_path):
    proc = _report(_job(tmp_path, intent=False))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "not recorded" in proc.stdout.partition(SEP)[0]
