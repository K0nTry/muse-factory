"""Phase 5 judge bypass tests (frozen for builders).

These define the expected Phase 5 behavior. On the unfixed base they FAIL
(red) because the Phase 5 features are missing, not because fixtures are
broken. Do not loosen these tests; make them pass by implementing the spec.
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import store  # noqa: E402
from board import compute_goal_hash, compute_plan_hash  # noqa: E402

BOARD = SCRIPTS / "board.py"
PREDISPATCH = SCRIPTS / "predispatch.py"
SUPERVISION_WATCH = SCRIPTS / "supervision_watch.py"
HEARTBEAT = SCRIPTS / "heartbeat.py"

HEADER = "| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |"
_GOAL_LINES = [
    "Goal: ship the thing",
    "Done means: the thing works and the tests pass",
    "Not-count example: code merged without passing tests",
]
_GOAL_REQUEST = (
    "Please ship the thing: it works end to end and the tests pass; "
    "merging code without passing tests would not count.\n"
)
_TICKET_SPECS = {}

def _run(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(BOARD), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
    )


def _run_script(script, *args, cwd=None):
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
    )


def _git(repo, *args):
    proc = subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _confirm_goal(job):
    proc = _run("confirm-goal", job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def _write_goal_request(job):
    req = job / "GOAL-REQUEST.md"
    if not req.exists():
        req.write_text(_GOAL_REQUEST, encoding="utf-8")
    intent = job / "INTENT.md"
    if not intent.exists():
        headings = (ROOT / "templates" / "intent.md").read_text(encoding="utf-8").splitlines()
        intent.write_text(
            "\n".join(
                f"{line}\n\nAgreed details.\n"
                for line in headings
                if line.startswith("## ")
            ),
            encoding="utf-8",
        )


def _gsd_trace(job, wp):
    """WP-03 fixture: recorded GSD load trace for builder-lane dispatches."""
    edir = Path(job) / "evidence"
    edir.mkdir(parents=True, exist_ok=True)
    (edir / f"gsd-load-{wp}.txt").write_text(
        "GSD PROVEN skill=gsd-fast "
        "path=C:/work/.opencode/skills/gsd-fast/SKILL.md\n", encoding="utf-8")


def _ticket(job, wp, deps="none", may=("src/a.py",), gate="python -m pytest -q",
            gate_resource=None, checks=None, reads=None, plan_rev=None, goal="goal text",
            model="opencode/muse-ember-1.1-free"):
    tdir = job / "tickets"
    tdir.mkdir(parents=True, exist_ok=True)
    lines = [f"# {wp}", "Milestone: M1", "Harness: opencode", "Lane: builder",
             f"Model: {model}", "Effort: max", "Paid: no", "Approval: not-required"]
    if plan_rev is not None:
        lines.append(f"Plan rev: {plan_rev}")
    if goal is not None:
        lines.append(f"Goal: {goal}")
    lines += [f"Depends on: {deps}", "May touch:"]
    lines += [f"- {p}" for p in may]
    lines.append("Tasks:")
    lines.append("1. do it")
    if gate is not None:
        lines.append(f"Gate: {gate}")
    if gate_resource is not None:
        lines.append(f"Gate resource: {gate_resource}")
    if checks is not None:
        lines.append("Checks:")
        lines += [f"- {c}: check text" for c in checks]
    if reads is not None:
        lines.append("Reads:")
        lines += [f"- {r}" for r in reads]
    rules = (ROOT / "templates" / "ticket.md").read_text(encoding="utf-8")
    lines += rules[rules.index("\nRules:") + 1:].splitlines()
    (tdir / f"{wp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _gsd_trace(job, wp)
    _TICKET_SPECS[(str(job), wp)] = dict(
        wp=wp, deps=deps, may=tuple(may), gate=gate, gate_resource=gate_resource,
        checks=tuple(checks) if checks else (),
        reads=tuple(reads) if reads else None, goal=goal, plan_rev=plan_rev, model=model,
    )


def _wp_section(wp, deps="none", may=("src/a.py",), gate="python gate1.py",
                checks=("C-01",), reads=None, gate_resource=None, goal="goal text", model=None):
    lines = [f"### {wp}: title", "Milestone: M1"]
    if goal:
        lines.append(f"Goal: {goal}")
    lines += ["Difficulty: S", f"Depends on: {deps}", "May touch:"]
    lines += [f"- {p}" for p in may]
    lines.append("Tasks:")
    lines.append("1. do it")
    if gate is not None:
        lines.append(f"Gate: {gate}")
    if gate_resource is not None:
        lines.append(f"Gate resource: {gate_resource}")
    lines.append("Checks:")
    lines += [f"{c}: check text" for c in checks]
    if reads is not None:
        lines.append("Reads:")
        lines += [f"- {r}" for r in reads]
    return lines


def _init(job):
    specs = [s for (j, _wp), s in sorted(_TICKET_SPECS.items()) if j == str(job)]
    if specs:
        rev = next((s["plan_rev"] for s in specs if s["plan_rev"]), "r1")
        lines = ["# PLAN", f"Plan rev: {rev}", "Goal milestone: M1",
                 "Design anchors: docs/arch.md", *_GOAL_LINES, "Frozen: none",
                 "Allowed paths: src/, docs/"]
        for s in specs:
            kw = {k: v for k, v in s.items() if k not in ("plan_rev", "model")}
            lines += _wp_section(**kw)
        job.mkdir(parents=True, exist_ok=True)
        (job / "PLAN.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        _write_goal_request(job)
    proc = _run("init", job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    if specs:
        _confirm_goal(job)
    return proc


def _write_board(job, rows):
    lines = [HEADER, "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for wp, status, attempt in rows:
        lines.append(f"| {wp} | {status} | 1 | none | - | - | {attempt} | - | - | - |")
    job.mkdir(parents=True, exist_ok=True)
    (job / "BOARD.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _rows(job):
    out = {}
    for line in (job / "BOARD.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 10 and cells[0].startswith("WP-"):
            out[cells[0]] = cells
    return out


def _intent(job):
    text = "# Intent\n\n" + "\n".join(
        f"## {section}\n\nAgreed details.\n"
        for section in ("Owner words", "Goal", "Bar", "Must not change", "Speed and cost",
                        "Proof of done", "Gates")
    )
    (job / "INTENT.md").write_text(text, encoding="utf-8")

# --- Spec 1: board.py report -------------------------------------------------

def _setup_job_for_report(job):
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1", model="opencode/muse-ember-1.1-free")
    _init(job)
    # dispatched event carries model (spec 5) and ticket hash
    ticket_hash = hashlib.sha256((job / "tickets" / "WP-001.md").read_bytes()).hexdigest()
    store.append(job, {
        "type": "dispatched", "wp": "WP-001",
        "repo": "/repo", "branch": "feat/wp-001", "base": "abc123",
        "ticket": ticket_hash, "owner": "builder-1", "attempt": 1,
        "model": "opencode/muse-ember-1.1-free",
        "ts": "2026-01-01T00:00:00Z",
    })
    # a failure event with fcode (spec 3 shape) so failures column is populated
    store.append(job, {
        "type": "rejected", "wp": "WP-001",
        "reasons": ["GATE FAIL"], "fcode": "F2",
        "ts": "2026-01-01T00:10:00Z",
    })


def test_report_one_line_per_wp_with_model_attempts_failures_not_measured(tmp_path):
    job = tmp_path / "job"
    _setup_job_for_report(job)
    proc = _run("report", job)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [l for l in proc.stdout.splitlines() if "WP-001" in l]
    assert len(lines) == 1, proc.stdout
    line = lines[0]
    assert "model=opencode/muse-ember-1.1-free" in line
    assert "attempts=1" in line
    assert "F2" in line
    assert "not measured" in line.lower()


def test_report_tampered_log_exits_2_and_mentions_line(tmp_path):
    job = tmp_path / "job"
    _setup_job_for_report(job)
    # tamper: break the chain by editing prev
    ev_path = job / "events.jsonl"
    lines = ev_path.read_text(encoding="utf-8").splitlines()
    bad = json.loads(lines[-1])
    bad["prev"] = "0" * 64
    lines[-1] = json.dumps(bad, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    ev_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    proc = _run("report", job)
    assert proc.returncode == 2
    err = (proc.stdout + proc.stderr).lower()
    assert "line" in err
    assert "broken" in err or "tamper" in err


def test_report_missing_board_exits_2(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    proc = _run("report", job)
    assert proc.returncode == 2
    err = (proc.stdout + proc.stderr).lower()
    assert "board missing" in err or "missing board" in err

# --- Spec 2: accept success auto-writes evidence card ------------------------

def _make_accept_success(job, tmp_path):
    """Create a real repo + dispatched WP so board accept can PASS."""
    specs = [dict(wp="WP-001", may=("src/a.py", "gate1.py"), gate="python gate1.py",
                  checks=("C-01",))]
    # build plan/ticket manually to control exact fields
    plan_lines = ["# PLAN", "Plan rev: r1", "Goal milestone: M1",
                  "Design anchors: docs/arch.md", *_GOAL_LINES,
                  "Frozen: none", "Allowed paths: src/, docs/"]
    plan_lines += _wp_section("WP-001", may=("src/a.py", "gate1.py"), gate="python gate1.py",
                              checks=("C-01",))
    job.mkdir(parents=True, exist_ok=True)
    (job / "PLAN.md").write_text("\n".join(plan_lines) + "\n", encoding="utf-8")
    _write_goal_request(job)
    _ticket(job, "WP-001", may=("src/a.py", "gate1.py"), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1")
    assert _run("init", job).returncode == 0
    _confirm_goal(job)

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "work/wp-001")
    proc = _run("transition", job, "WP-001", "RUNNING", "--owner", "b1", cwd=repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("VALUE = 2\n", encoding="utf-8")
    (repo / "gate1.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "work")
    head = _git(repo, "rev-parse", "HEAD")
    ret = job / "returns" / "WP-001.md"
    ret.parent.mkdir(parents=True, exist_ok=True)
    ret.write_text("\n".join([
        "# Return WP-001", "STATUS: PASS", "Attempt: 1 of 2",
        f"Identity: branch=work/wp-001 base={base} head={head}",
        "Skills: unlazy=loaded ponytail=lite gsd=core:gsd-fast session=ses-test-fixture", "Commits:",
        f"- {head} set VALUE to 2 and add gate", "Gate: python gate1.py",
        "exit=0", "0 passed in 0.01s", "Checks:",
        "- C-01: PASS python gate1.py exit=0", "Files:", "- src/a.py",
        "- gate1.py", "UNCHECKED: none",
        "Notes: gate red on base, green on head."]) + "\n", encoding="utf-8")
    return repo


def test_accept_success_writes_evidence_card_with_verdict_pass(tmp_path):
    job = tmp_path / "job"
    repo = _make_accept_success(job, tmp_path)
    proc = _run("accept", job, "WP-001", cwd=repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    card = job / "evidence" / "WP-001-evidence-card.md"
    assert card.is_file(), f"missing evidence card; evidence dir has: {list((job / 'evidence').glob('*'))}"
    text = card.read_text(encoding="utf-8")
    assert "Verdict: PASS" in text

# --- Spec 3: accept REJECT auto-writes failure card + fcode ------------------

def _setup_running_bad_dispatch(job):
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1")
    _init(job)
    ticket_hash = hashlib.sha256((job / "tickets" / "WP-001.md").read_bytes()).hexdigest()
    # dispatched event with bogus repo so accept proof fails -> REJECT
    store.append(job, {
        "type": "dispatched", "wp": "WP-001",
        "repo": str(job / "no-such-repo"), "branch": "work/wp-001",
        "base": "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
        "ticket": ticket_hash, "owner": "builder-1", "attempt": 1,
        "model": "opencode/muse-ember-1.1-free",
        "ts": "2026-01-01T00:00:00Z",
    })


def test_accept_reject_writes_failure_card_and_fcode_event(tmp_path):
    job = tmp_path / "job"
    _setup_running_bad_dispatch(job)
    proc = _run("accept", job, "WP-001")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "REJECT" in proc.stdout
    card = job / "rejected" / "WP-001-failure-card.md"
    assert card.is_file(), f"missing failure card; rejected dir: {list((job / 'rejected').glob('*')) if (job / 'rejected').exists() else 'no dir'}"
    text = card.read_text(encoding="utf-8")
    assert "## 1. What failed" in text
    assert "## 2. What you do now" in text
    assert "## 3. Copy this if you want help" in text
    import re
    m = re.search(r"\bF(?:[0-9]|1[0-8])\b", text)
    assert m, f"no F-code token F0-F18 in card:\n{text}"
    # rejected event carries fcode field
    events = store.read_events(job)
    rejected = [e for e in events if e.get("type") == "rejected" and e.get("wp") == "WP-001"]
    assert rejected, f"no rejected event: {events}"
    assert "fcode" in rejected[-1], f"rejected event missing fcode: {rejected[-1]}"
    assert re.fullmatch(r"F(?:[0-9]|1[0-8])", str(rejected[-1]["fcode"]))

# --- Spec 4: transition to BLOCKED/STOPPED auto-writes failure card ---------

@pytest.mark.parametrize("status,note,expected_fcode", [
    ("BLOCKED", "F7 gate keeps failing", "F7"),
    ("STOPPED", "owner paused this", "F0"),
])
def test_transition_blocked_or_stopped_writes_failure_card(tmp_path, status, note, expected_fcode):
    job = tmp_path / f"job-{status.lower()}"
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1")
    _init(job)
    proc = _run("transition", job, "WP-001", status, "--note", note)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    card = job / "rejected" / "WP-001-failure-card.md"
    assert card.is_file(), f"missing failure card for {status}; rejected dir: {list((job / 'rejected').glob('*')) if (job / 'rejected').exists() else 'no dir'}"
    text = card.read_text(encoding="utf-8")
    assert "## 1. What failed" in text
    assert "## 2. What you do now" in text
    assert "## 3. Copy this if you want help" in text
    import re
    tokens = re.findall(r"\bF(?:[0-9]|1[0-8])\b", text)
    assert expected_fcode in tokens, f"expected {expected_fcode} in card, got {tokens}\n{text}"

# --- Spec 5: dispatched events record model ---------------------------------

def test_dispatched_event_records_ticket_model(tmp_path):
    job = tmp_path / "job"
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1", model="opencode/muse-ember-1.1-free")
    _init(job)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "work/wp-001")
    proc = _run("transition", job, "WP-001", "RUNNING", "--owner", "b1", cwd=repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    events = store.read_events(job)
    dispatched = [e for e in events if e.get("type") == "dispatched" and e.get("wp") == "WP-001"]
    assert dispatched, f"no dispatched event: {events}"
    assert dispatched[-1].get("model") == "opencode/muse-ember-1.1-free"

# --- Spec 6: predispatch blocks same ticket+model after failure --------------

def _setup_retry_scenario(job, model="opencode/muse-ember-1.1-free"):
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1", model=model)
    _init(job)
    _write_board(job, [("WP-001", "TODO", 0)])
    ticket_hash = hashlib.sha256((job / "tickets" / "WP-001.md").read_bytes()).hexdigest()
    # one prior dispatch with this exact ticket+model
    store.append(job, {
        "type": "dispatched", "wp": "WP-001",
        "repo": "/repo", "branch": "work/wp-001", "base": "abc123",
        "ticket": ticket_hash, "owner": "b1", "attempt": 1,
        "model": model,
        "ts": "2026-01-01T00:00:00Z",
    })
    # failure event (rejected) carrying fcode
    store.append(job, {
        "type": "rejected", "wp": "WP-001",
        "reasons": ["gate failed"], "fcode": "F4",
        "ts": "2026-01-01T00:05:00Z",
    })
    # board/log state after rejection goes back to TODO for a retry; model the
    # real state with a transition event.
    store.append(job, {
        "type": "transition", "wp": "WP-001", "status": "TODO",
        "owner": "-", "note": "retry",
        "ts": "2026-01-01T00:06:00Z",
    })
    return ticket_hash


def test_predispatch_blocks_same_ticket_same_model_after_failure(tmp_path):
    job = tmp_path / "job"
    _setup_retry_scenario(job, model="opencode/muse-ember-1.1-free")
    import predispatch
    decision, reasons, _fields = predispatch.check(job, "WP-001")
    joined = " ".join(reasons).lower()
    assert decision == "BLOCK", (decision, reasons)
    assert "same ticket" in joined
    assert "f4" in joined
    assert "muse" in joined

    # changing ticket Model to another free model makes that reason disappear
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1", model="opencode/qwen3-coder-free")
    decision2, reasons2, _fields2 = predispatch.check(job, "WP-001")
    joined2 = " ".join(reasons2).lower()
    assert "same ticket" not in joined2, reasons2

# --- Spec 7: one freshness (heartbeat and board agree) ----------------------

def _setup_running_job(job):
    _ticket(job, "WP-001", may=("src/a.py",), gate="python gate1.py",
            checks=["C-01"], plan_rev="r1")
    _init(job)
    ticket_hash = hashlib.sha256((job / "tickets" / "WP-001.md").read_bytes()).hexdigest()
    store.append(job, {
        "type": "dispatched", "wp": "WP-001",
        "repo": "/repo", "branch": "work/wp-001", "base": "abc123",
        "ticket": ticket_hash, "owner": "b1", "attempt": 1,
        "model": "opencode/muse-ember-1.1-free",
        "ts": "2026-01-01T00:00:00Z",
    })
    # ensure board file exists with the row (init already did)


def _write_state(job, updated_dt):
    stamp = updated_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    (job / "STATE.md").write_text(f"# STATE\nUpdated: {stamp}\n", encoding="utf-8")


def _board_supervision_lost(job):
    proc = _run("status", job)
    out = proc.stdout + proc.stderr
    return proc.returncode == 3 and "SUPERVISION LOST" in out


def test_freshness_old_updated_fresh_mtime_stale_and_lost(tmp_path):
    job = tmp_path / "job"
    _setup_running_job(job)
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    _write_state(job, old)
    # make mtime fresh
    now_ts = datetime.now(timezone.utc).timestamp()
    os.utime(job / "STATE.md", (now_ts, now_ts))

    import heartbeat
    hb = heartbeat.status(str(job / "STATE.md"), 30)
    lost = _board_supervision_lost(job)
    # one freshness: both must agree (stale+lost)
    assert hb == "STALE"
    assert lost is True


def test_freshness_fresh_updated_old_mtime_fresh_and_not_lost(tmp_path):
    job = tmp_path / "job"
    _setup_running_job(job)
    fresh = datetime.now(timezone.utc)
    _write_state(job, fresh)
    # make mtime old (2h ago)
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()
    os.utime(job / "STATE.md", (old_ts, old_ts))

    import heartbeat
    hb = heartbeat.status(str(job / "STATE.md"), 30)
    lost = _board_supervision_lost(job)
    # one freshness: both must agree (fresh+not lost)
    assert hb == "FRESH"
    assert lost is False

# --- Spec 8: supervision_watch --classify structured/contradiction -> UNCLEAR 

_CLASSIFY_CASES = [
    ({"status": "done", "text": ""}, "DONE"),
    ({"status": "done", "text": "tests failed"}, "UNCLEAR"),
    ({"status": "error", "text": "completed successfully"}, "UNCLEAR"),
    ({"status": "blocked", "text": "done successfully"}, "UNCLEAR"),
    ({"text": "BLOCKED waiting"}, "UNCLEAR"),  # missing status
    ({"status": "running", "text": "error occurred"}, "UNCLEAR"),
    ({"status": "usage_hit", "text": ""}, "USAGE_HIT"),
    ({"status": "failed", "text": "rate limit exceeded"}, "USAGE_HIT"),
    ({"pending_count": 1, "status": "failed", "text": ""}, "UNCLEAR"),
    ({"status": "question", "text": ""}, "QUESTION"),
]


@pytest.mark.parametrize("event,expected", _CLASSIFY_CASES)
def test_classify_structured_contradictions(tmp_path, event, expected):
    p = tmp_path / "event.json"
    p.write_text(json.dumps(event), encoding="utf-8")
    proc = _run_script(SUPERVISION_WATCH, "--classify", str(p))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = proc.stdout.strip()
    # Folded guard: the contradiction rule (structured status only; contradictory
    # text vs status -> UNCLEAR) must hold for the whole case table. This keeps
    # the positive cases in-scope while ensuring the test fails on base where
    # contradiction detection is missing.
    for ev, exp in _CLASSIFY_CASES:
        pp = tmp_path / f"g-{abs(hash(json.dumps(ev, sort_keys=True)))}.json"
        pp.write_text(json.dumps(ev), encoding="utf-8")
        r = _run_script(SUPERVISION_WATCH, "--classify", str(pp))
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.strip() == exp
    assert got == expected

# --- Spec 9: deleted scripts/tests absent; setup.py REQUIRED cleaned --------

def test_deleted_scripts_and_tests_absent_and_setup_not_requiring_them():
    absent = [
        "scripts/run_ledger.py",
        "scripts/run_report.py",
        "scripts/wiring_check.py",
        "scripts/daily_state.py",
        "tests/test_run_ledger.py",
        "tests/test_run_report.py",
        "tests/test_wiring_check.py",
        "tests/test_daily_state.py",
    ]
    for rel in absent:
        assert not (ROOT / rel).exists(), f"{rel} must be absent"

    setup_text = (ROOT / "scripts" / "setup.py").read_text(encoding="utf-8")
    required_block = setup_text.split("REQUIRED", 1)[-1].split("]", 1)[0]
    for name in ["run_ledger.py", "run_report.py", "wiring_check.py", "daily_state.py"]:
        assert name not in required_block, f"setup.py REQUIRED still lists {name}"
