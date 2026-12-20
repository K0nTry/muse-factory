#!/usr/bin/env python3
"""Build a redacted evidence card from a Return file: share without secrets."""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from failure_card import redact

FOOTER = (
    "Redacted for sharing: secrets and personal paths removed. "
    "Verify against the original Return/gate output."
)

STATUS_RE = re.compile(r"^STATUS:\s*(PASS|FAIL)\b")
ATTEMPT_RE = re.compile(r"^Attempt:\s*(.*)$")
GATE_RE = re.compile(r"^Gate:\s*(.*)$")
EXIT_RE = re.compile(r"^exit=(\S+)\s*$")
CHECK_RE = re.compile(r"^-\s*C-[^:]+:\s*(PASS|FAIL)\b")
FILE_RE = re.compile(r"^-\s+(.+)$")
NOTES_RE = re.compile(r"^Notes:\s*(.*)$")
HEADERS = ("STATUS:", "Attempt:", "Identity:", "Skills:", "Commits:",
           "Gate:", "Checks:", "Files:", "UNCHECKED:", "Notes:")


def parse(text):
    title = "Return"
    status = None
    attempt = ""
    gate = ""
    gate_exit = None
    exit_count = 0
    notes = ""
    passed = failed = 0
    files = []
    mode = None
    in_gate = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("# Return "):
            title = line[len("# Return "):].strip() or "Return"
            continue
        m = STATUS_RE.match(line)
        if m:
            if status is None:  # first STATUS wins; gate output cannot overwrite it
                status = m.group(1)
            mode = None
            continue
        m = ATTEMPT_RE.match(line)
        if m:
            attempt = m.group(1).strip()
            mode = None
            continue
        m = GATE_RE.match(line)
        if m:
            gate = m.group(1).strip()
            in_gate = True
            mode = None
            continue
        if line == "Checks:":
            mode = "checks"
            continue
        if line == "Files:":
            mode = "files"
            continue
        m = NOTES_RE.match(line)
        if m:
            if not notes:
                notes = m.group(1).strip()
            mode = None
            continue
        if in_gate:
            m = EXIT_RE.match(line)
            if m:
                exit_count += 1
                if gate_exit is None:
                    gate_exit = m.group(1)
                continue
            if line.startswith(HEADERS):
                in_gate = False
            # otherwise gate output lines: keep looking for exit=
        if mode == "checks":
            m = CHECK_RE.match(line)
            if m:
                if m.group(1) == "PASS":
                    passed += 1
                else:
                    failed += 1
            continue
        if mode == "files":
            m = FILE_RE.match(line)
            if m:
                files.append(m.group(1).strip())
            continue
        if line.startswith(HEADERS):
            mode = None
    return (title, status, attempt, gate, gate_exit, passed, failed,
            files, notes, exit_count)


def render(text, ticket_text=None):
    (title, status, attempt, gate, gate_exit, passed, failed,
     files, notes, exit_count) = parse(text)
    if status is None:
        raise ValueError("no STATUS line")
    if ticket_text is not None:
        from return_check import check
        result, _ = check(ticket_text, text)
        verdict = "PASS" if result == "ACCEPT" else "FAIL"
    else:
        # Verdict from evidence, never from the STATUS text alone.
        verdict = "PASS" if (status == "PASS" and exit_count == 1
                             and gate_exit == "0" and passed >= 1
                             and failed == 0) else "FAIL"
    lines = [
        f"# Evidence Card - {redact(title)}",
        f"Verdict: {verdict}",
        f"Gate: {redact(gate) if gate else 'unknown'} "
        f"(exit {redact(gate_exit) if gate_exit is not None else 'unknown'})",
    ]
    if passed + failed:
        lines.append(f"Checks: {passed} passed, {failed} failed")
    else:
        lines.append("Checks: none listed")
    lines.append(f"Files changed: {len(files)}")
    lines += [f"- {redact(p)}" for p in files[:20]]
    if len(files) > 20:
        lines.append(f"- +{len(files) - 20} more")
    lines.append(f"Attempts: {redact(attempt) if attempt else 'unknown'}")
    clean_notes = redact(" ".join(notes.split()))[:160] if notes.split() else ""
    lines.append(f"Notes: {clean_notes if clean_notes else 'none'}")
    lines.append(FOOTER)
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a redacted evidence card from a Return file.",
        usage="evidence_card.py <return.md> [--out FILE] [--ticket FILE]",
    )
    parser.add_argument("return_path")
    parser.add_argument("--out")
    parser.add_argument("--ticket", help="ticket file; verdict comes from return_check")
    args = parser.parse_args(argv)
    try:
        text = Path(args.return_path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read {args.return_path}: {exc.strerror or exc}",
              file=sys.stderr)
        return 2
    ticket_text = None
    if args.ticket:
        try:
            ticket_text = Path(args.ticket).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot read {args.ticket}: {exc.strerror or exc}",
                  file=sys.stderr)
            return 2
    try:
        card = render(text, ticket_text)
    except ValueError as exc:
        print(f"error: {exc} in {args.return_path}", file=sys.stderr)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print(card, end="")
    if args.out:
        Path(args.out).write_text(card, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
