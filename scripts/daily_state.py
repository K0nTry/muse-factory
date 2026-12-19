#!/usr/bin/env python3
"""Daily settle note: parse job STATE.md, resolve previous thread, write daily/<date>.md."""
import argparse
import datetime
import os
import sqlite3
import sys
from pathlib import Path

STATE_KEYS = ("Updated", "Phase", "Attempts", "Next", "Result", "Stop reason")
DEFAULT_DB = Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def parse_state(text):
    fields = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return {key: fields.get(key) or "UNKNOWN" for key in STATE_KEYS}


def _norm_dir(path):
    # Resolve both sides: a stored session directory may be a symlinked, 8.3, or
    # './'-style path that only matches after canonicalisation (Windows-local bug).
    try:
        path = Path(path).resolve()
    except OSError:
        pass
    return os.path.normcase(str(path).replace("\\", "/").rstrip("/"))


def previous_thread_from_db(jobdir, db_path):
    """Latest session_v2 id whose directory matches jobdir; UNKNOWN on any failure."""
    try:
        db = Path(db_path).expanduser()
        if not db.is_file():
            return "UNKNOWN"
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT id, directory FROM session_v2 ORDER BY time_updated DESC"
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return "UNKNOWN"
    want = _norm_dir(Path(jobdir).resolve())
    for sid, directory in rows:
        if directory is not None and _norm_dir(directory) == want:
            return str(sid)
    return "UNKNOWN"


def settle(args):
    job = Path(args.jobdir)
    state_path = job / "STATE.md"
    if not state_path.is_file():
        print(f"error: STATE.md missing: {state_path}", file=sys.stderr)
        return 2
    date = args.date or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        print(f"error: invalid --date (want YYYY-MM-DD): {date}", file=sys.stderr)
        return 2
    try:
        fields = parse_state(state_path.read_text(encoding="utf-8"))
    except OSError as e:
        print(f"error: cannot read {state_path}: {e}", file=sys.stderr)
        return 2
    prev = args.previous_thread or previous_thread_from_db(job, args.db)
    now = datetime.datetime.now().strftime("%H:%M:%S")
    lines = [
        f"# Daily {date}",
        "",
        f"## Settle {now}",
        f"Updated: {fields['Updated']}",
        f"Phase: {fields['Phase']}",
        f"Attempts: {fields['Attempts']}",
        f"Previous thread: {prev}",
        f"Next: {fields['Next']}",
        f"Result: {fields['Result']}",
        f"Stop reason: {fields['Stop reason']}",
    ]
    daily = job / "daily"
    daily.mkdir(parents=True, exist_ok=True)
    out = daily / f"{date}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"HANDOFF previous-thread={prev} phase={fields['Phase']} next={fields['Next']} file={out}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Daily state settle note.")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("settle", help="write today's settle block from STATE.md")
    s.add_argument("jobdir")
    s.add_argument("--db", default=str(DEFAULT_DB), help="opencode session db (read-only lookup)")
    s.add_argument("--previous-thread", default=None, help="explicit previous thread id")
    s.add_argument("--date", default=None, help="YYYY-MM-DD (default today local)")
    args = ap.parse_args(argv)
    if args.command == "settle":
        return settle(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
