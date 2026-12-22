"""Return check: reject partial work, accept a complete PASS or an honest FAIL.

Phase 1 (A2/A4, B3-B5): the Gate block requires exactly one `exit=` and it must
be 0; a Check reported PASS must not carry a non-zero exit; a Rules section that
differs from the canonical template is rejected via ticket_lint.rules_errors;
`gsd=lite` is rejected in a builder lane regardless of Rules; a degenerate
Identity (base == head) is rejected on its face. A canonical PASS Return must
carry session evidence (`session=<id>`) beside `gsd=core:<name>` — the
declaration alone is not proof. At the CLI, a Return whose
Identity disagrees with the recorded `dispatched` event is rejected; with no
event log the board `accept` flow enforces the full chain instead."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from ticket_lint import (canonical_rules, check_ids, may_touch, rules_block,
                         rules_errors)

FIELDS = ["STATUS", "Attempt", "Identity", "Skills", "Commits",
          "Gate", "Checks", "Files", "UNCHECKED", "Notes"]
TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "return.md"
PLACEHOLDER = re.compile(r"<[^<>\n]+>")
EVIDENCE = re.compile(r"^(PASS|FAIL) (.+) exit=(-?\d+)\b")
IDENTITY_FIELD = re.compile(r"\b(branch|base|head)=(\S+)")
MODE_LINE = re.compile(r"^\s*(Records|Work range):")
RANGE_LINE = re.compile(r"^Work range:\s+([0-9a-f]{40})\.\.([0-9a-f]{40})$")


def _fields(text):
    matches = list(re.finditer(r"^(" + "|".join(FIELDS) + r"):[ \t]*", text, re.M))
    found = [match[1] for match in matches]
    values = {
        match[1]: text[match.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip()
        for i, match in enumerate(matches)
    }
    return found, values


def proof_mode(ticket_text):
    """Proof mode from the ticket header (lines before `May touch:`):
    ('normal', None), ('records', None), ('range', (base, tip)) or
    ('error', message). An error is always a rejection (fail closed)."""
    header = []
    for line in ticket_text.splitlines():
        if line.strip() == "May touch:":
            break
        header.append(line.strip())
    modes = [line for line in header if MODE_LINE.match(line)]
    if not modes:
        return "normal", None
    if len(modes) > 1:
        return "error", "repeated or mixed proof mode lines: use exactly one Records or Work range line"
    line = modes[0]
    if line == "Records: yes":
        return "records", None
    match = RANGE_LINE.match(line)
    if match:
        return "range", (match[1], match[2])
    if line.startswith("Work range:"):
        return "error", f"malformed Work range (need <base>..<tip> with full 40-char lowercase shas): {line!r}"
    return "error", f"malformed Records line (only 'Records: yes' is allowed): {line!r}"


def check(ticket_text, return_text, actual_files=None, base_dir=None):
    """Return (verdict, reasons) for one Return against its ticket."""
    reasons = []
    found, values = _fields(return_text)
    missing = [field for field in FIELDS if field not in found]
    repeated = [field for field in FIELDS if found.count(field) > 1]
    if missing:
        reasons.append(f"Missing Return fields: {', '.join(missing)}")
    if repeated:
        reasons.append(f"Repeated Return fields: {', '.join(repeated)}")
    if not missing and not repeated and found != FIELDS:
        reasons.append("Return fields out of order")
    if reasons:
        return "REJECT", reasons
    empty = [field for field in FIELDS if not values[field]]
    if empty:
        return "REJECT", [f"Empty Return fields: {', '.join(empty)}"]

    status = values["STATUS"].splitlines()[0].strip()
    if status not in ("PASS", "FAIL"):
        reasons.append(f"STATUS must be PASS or FAIL, got {status!r}")
    template_tokens = set(PLACEHOLDER.findall(TEMPLATE.read_text(encoding="utf-8")))
    left = sorted(template_tokens & set(PLACEHOLDER.findall(return_text)))
    if left:
        reasons.append(f"Raw template tokens left: {', '.join(left)}")
    if "WP-000" in return_text:
        reasons.append("Raw template text left: WP-000")
    if "missing" in values["Skills"].lower():
        reasons.append("Skills report contains missing")
    rules = rules_block(ticket_text)
    if rules is not None and re.search(r"^Lane:\s*\S", ticket_text, re.M):
        # A4/B5: a changed Rules section opens the GSD guard - never allowed.
        rule_errs = rules_errors(ticket_text)
        if rule_errs:
            reasons.append("RULES: " + "; ".join(rule_errs))
    skills = values["Skills"]
    if re.search(r"\bgsd=lite\b", skills):
        # B5: gsd=lite is rejected in a builder lane regardless of Rules.
        reasons.append("GSD-lite forbidden: lane stop")
    elif rules == canonical_rules() and status == "PASS":
        # WP-03: the gsd= declaration alone is not proof; a canonical PASS
        # Return must also name the session whose GSD load was recorded.
        if not re.search(r"\bgsd=core:\S+", skills):
            reasons.append("GSD load proof missing: lane stop")
        elif not re.search(r"\bsession=\S+", skills):
            reasons.append("GSD session evidence missing: lane stop")
    mode, value = proof_mode(ticket_text)
    if mode == "error":
        reasons.append(f"PROOF MODE: {value}")
    identity = dict(IDENTITY_FIELD.findall(values["Identity"]))
    same = bool(identity.get("base")) and identity.get("base") == identity.get("head")
    if mode == "records" and not same:
        reasons.append("RECORDS: Identity head must equal base (the lane commits nothing)")
    elif mode != "records" and same:
        # B4: base == head can never prove a change - reject on its face.
        reasons.append("degenerate Identity: base == head can never prove a change")
    if mode == "range" and identity.get("base") and identity["base"] != value[0]:
        reasons.append(f"RANGE: Identity base {identity['base']} is not the Work range base {value[0]}")
    files = set(re.findall(r"^- (.+)$", values["Files"], re.M))
    outside = sorted(files - set(may_touch(ticket_text)))
    if outside:
        reasons.append(f"SCOPE: Files outside May touch: {', '.join(outside)}")
    if actual_files is not None and set(actual_files) != files:
        actual = set(actual_files)
        reasons.append("FILES: actual files differ: "
                       f"missing={sorted(files - actual)} extra={sorted(actual - files)}")
    if base_dir is not None:
        base = Path(base_dir)
        for path in sorted(files):
            if not (base / path).exists():
                reasons.append(f"FALSE_CLAIM: claimed file does not exist: {path}")
    if reasons:
        return "REJECT", reasons
    if status == "FAIL":
        return "HONEST_FAIL", []

    if values["UNCHECKED"] != "none":
        reasons.append("UNCHECKED is not none")
    gate = values["Gate"].splitlines()
    # B3a: exactly one exit= in the Gate block, and it must be 0. A block
    # carrying a failing run and a passing run at once is rejected.
    exits = re.findall(r"\bexit=(-?\d+)", "\n".join(gate[1:]))
    if len(gate) < 2 or len(exits) != 1 or exits[0] != "0":
        reasons.append("Gate block needs exactly one exit= and it must be exit=0")
    evidence = {}
    for line in values["Checks"].splitlines():
        match = re.match(r"^- (C-\d+):", line)
        if not match:
            continue
        parsed = EVIDENCE.match(line.split(":", 1)[1].strip())
        if not parsed:
            reasons.append(f"Incomplete check evidence: {line.strip()}")
            continue
        if parsed[1] == "PASS" and parsed[3] != "0":
            # B3b: a Check reported PASS while its command exited non-zero.
            reasons.append(f"Check {match[1]}: PASS with exit={parsed[3]}")
        evidence.setdefault(match[1], set()).add(parsed[1])
    for check_id, _ in check_ids(ticket_text):
        if "PASS" not in evidence.get(check_id, set()):
            reasons.append(f"Check {check_id} absent or not PASS")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []


def _actual_files(repo, return_text, ticket_text=""):
    mode, value = proof_mode(ticket_text)
    if mode == "error":
        raise ValueError(value)
    if mode == "records":
        return list(may_touch(ticket_text))
    _, values = _fields(return_text)
    identity = dict(IDENTITY_FIELD.findall(values.get("Identity", "")))
    if "base" not in identity or "head" not in identity:
        raise ValueError("Identity lacks base= or head=")
    base, tip = value if mode == "range" else (identity["base"], identity["head"])
    result = subprocess.run(
        ["git", "-C", repo, "diff", "--name-only", "-z", base, tip],
        capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip() or "git diff failed")
    return [path for path in result.stdout.decode("utf-8").split("\0") if path]


def _dispatch_mismatch(ticket_path, report_text):
    """Compare the Return Identity with the recorded dispatch event, if any.

    Fail closed only when a dispatched event exists and disagrees; with no
    event log the board `accept` flow enforces the full chain instead."""
    wp = Path(ticket_path).stem
    events_path = Path(ticket_path).resolve().parent.parent / "events.jsonl"
    if not events_path.is_file():
        return []
    dispatched = None
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "dispatched" \
                and event.get("wp") == wp:
            dispatched = event
    if not dispatched:
        return []
    ticket_text = Path(ticket_path).read_text(encoding="utf-8", errors="replace") \
        if Path(ticket_path).is_file() else ""
    mode, value = proof_mode(ticket_text)
    expected = {"branch": dispatched.get("branch"), "base": dispatched.get("base")}
    if mode == "range":
        expected["base"] = value[0]
    _, values = _fields(report_text)
    ident = dict(IDENTITY_FIELD.findall(values.get("Identity", "")))
    return [f"{key}: expected={expected[key]} return={ident[key]}"
            for key in ("branch", "base")
            if expected[key] and ident.get(key) and expected[key] != ident[key]]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Return check: reject partial work.")
    parser.add_argument("ticket")
    parser.add_argument("return_file")
    parser.add_argument("--repo", help="compute actual files from Identity base/head in this git repo")
    parser.add_argument("--base-dir", help="claimed Files must exist under this dir (default: --repo)")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ticket = Path(args.ticket).read_text(encoding="utf-8")
    report = Path(args.return_file).read_text(encoding="utf-8")
    mode, value = proof_mode(ticket)
    if mode == "error":
        print("REJECT")
        print(f"PROOF MODE: {value}")
        return 1
    mismatch = _dispatch_mismatch(args.ticket, report)
    if mismatch:
        print("REJECT")
        print("IDENTITY: differs from the recorded dispatch or Work range - " + "; ".join(mismatch))
        return 1
    actual = None
    if args.repo:
        try:
            actual = _actual_files(args.repo, report, ticket)
        except (ValueError, OSError) as error:
            print("REJECT")
            print(f"GIT: {error}")
            return 1
    verdict, reasons = check(ticket, report, actual,
                             base_dir=args.base_dir or args.repo)
    print(verdict)
    for reason in reasons:
        print(reason)
    return {"ACCEPT": 0, "HONEST_FAIL": 2}.get(verdict, 1)


if __name__ == "__main__":
    sys.exit(main())