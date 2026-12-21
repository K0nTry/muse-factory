#!/usr/bin/env python3
"""Supervision watcher: classify recent OpenCode sessions from the local db.

Read-only sqlite (uri mode=ro) on ~/.local/share/opencode/opencode.db.
Prints `EVENT <STATE> <id> <title>` lines with sanitised titles only;
part text/content is never printed. Missing db/tables -> exit 2.
Loop mode (default): poll, print only per-session state transitions.
--state-file PATH: persist {session_id: last_reported_state} as JSON so
dedup survives restarts; corrupt/unreadable file warns and starts empty.
--readback --ticket PATH: compare T3 lane evidence and report field names.
--classify EVENT_JSON: classify one thread event without echoing its contents.
--skills SESSION: prove GSD load from one session — a GSD skill file read in
the session prints `GSD PROVEN skill=gsd-... path=...` exit 0, else
`GSD MISSING session=...` exit 1 (db errors stay exit 2).
--tick JOBDIR: WP-07 short supervision tick — one pass, then end; NEVER
calls a model; writes only predetermined actions (one `quiet` event per open
round plus <jobdir>/tick.state). Quiet rule: an open round (dispatched with
no accepted/rejected after) + nothing new in events.jsonl for --quiet-sec
(default 300) + no OpenCode session actively updated inside the window ->
append one `quiet` event per open wp, once per quiet episode (a new event
resets the episode). Bound: 11 min = 5 silence + up to 5 to the next tick
+ 1 run; a lane declaring a long command may raise --quiet-sec to 900
(15 min). OpenCode leg reads the local db as --once does; a missing or
unusable db warns and the event rule alone judges. Pi leg compares the
recorded `t3 thread show` output (--t3-file PATH) between two ticks via
<jobdir>/t3_last.txt — recorded inputs/outputs, never a live T3 call.
Prints `TICK ok lanes=<open rounds> quiet=<events written> cooling=
<usage_hit events> pi=<unchanged|changed|unobserved>`; exit 0. Missing
jobdir or tampered events log -> exit 2.
"""
import argparse
import errno
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from collections.abc import Mapping
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

import heartbeat
import store
from ticket_lint import ticket_fields

DEFAULT_DB = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
SESSION_COLS = ("id", "title", "time_created", "time_updated", "time_idle", "idle_outcome")
_OUTCOMES = {"failed": "FAILED", "succeeded": "FINISH", "interrupted": "INTERRUPTED"}
_PART_LIMIT = 20
_READ_FAILURE_LIMIT = 3
_T3_FIELDS = {
    "provider": ("providerInstanceId", "provider"),
    "model": ("model",),
    "harness": ("driverKind", "harness"),
    "effort": ("reasoningEffort", "variant"),
    "role": ("role", "lane"),
    "permission": ("runtimeMode", "permission"),
}
# A GSD skill file read: a path carrying a gsd-<name> directory segment or a
# gsd-<name>.md file. Prose mentions and gsd=core: declarations never match —
# only file paths inside tool inputs do.
_GSD_SKILL_PATH_RE = re.compile(
    r"[^\s\"'<>|]*(?:[/\\]gsd-[\w.-]+[/\\][^\s\"'<>|]+|[/\\]gsd-[\w.-]+\.md)")
_GSD_SKILL_NAME_RE = re.compile(r"[/\\](gsd-[\w.-]+?)(?:[/\\]|\.md)")


def _field(row, key, idx):
    if isinstance(row, Mapping):
        return row.get(key)
    if isinstance(row, (tuple, list)):
        return row[idx] if idx < len(row) else None
    try:
        return row[key]
    except Exception:
        return getattr(row, key, None)


def _parts(latest_parts):
    """Yield (type, data_dict) most-recent-first. Parts may be parsed dicts,
    {'type':..,'data':json-or-dict} rows, (type, data) tuples, or JSON text."""
    if latest_parts is None:
        return
    if isinstance(latest_parts, (Mapping, str)):
        latest_parts = [latest_parts]
    for part in latest_parts:
        col_type, data = None, part
        if isinstance(part, (tuple, list)) and len(part) >= 2:
            col_type, data = part[0], part[1]
        elif isinstance(part, Mapping) and "data" in part:
            col_type, data = part.get("type"), part["data"]
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        if not isinstance(data, Mapping):
            data = {}
        yield col_type or data.get("type"), data


def _iter_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def _gsd_skill_evidence(value):
    """(skill, path) when value is a GSD skill file path, else None."""
    if not isinstance(value, str):
        return None
    match = _GSD_SKILL_PATH_RE.search(value)
    if not match:
        return None
    name = _GSD_SKILL_NAME_RE.search(match.group(0))
    if not name:
        return None
    return name.group(1), match.group(0)


def _skills_proof(args):
    """WP-03: GSD load proof for one session — a completed read-tool part
    whose input path is a GSD skill file. Edit/write content and prose
    mentions are not reads. Read-only db access, same as watch."""
    db = Path(args.db or DEFAULT_DB).expanduser()
    if not db.is_file():
        print(f"error: database not found: {db}", file=sys.stderr)
        return 2
    try:
        conn = _open(db)
    except (sqlite3.Error, ValueError) as e:
        print(f"error: cannot open database {db}: {e}", file=sys.stderr)
        return 2
    try:
        order = _part_order(conn)
        for (data,) in conn.execute(
                f"SELECT data FROM session_part WHERE session_id=? ORDER BY {order}",
                (args.skills,)):
            if isinstance(data, (bytes, bytearray)):
                data = bytes(data).decode("utf-8", "replace")
            try:
                part = json.loads(data) if isinstance(data, str) else data
            except ValueError:
                continue
            if not isinstance(part, Mapping) or part.get("type") != "tool":
                continue
            if (part.get("name") or part.get("tool")) != "read":
                continue
            state = part.get("state")
            if not isinstance(state, Mapping):
                continue
            status = state.get("status")
            if status is not None and status != "completed":
                continue
            for value in _iter_strings(state.get("input")):
                found = _gsd_skill_evidence(value)
                if found:
                    skill, path = found
                    print(f"GSD PROVEN skill={skill} path={path}")
                    return 0
        print(f"GSD MISSING session={args.skills}")
        return 1
    finally:
        conn.close()


def classify(session_row, latest_parts, now_ms=None, stall_after_sec=300):
    """Pure: one of PENDING-QUESTION, FAILED, FINISH, INTERRUPTED, STALL,
    RUNNING, IDLE-UNKNOWN. Pending (latest tool part only) beats outcomes
    and stall. latest_parts is most-recent-first."""
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    for ptype, data in _parts(latest_parts):
        name = data.get("tool") or data.get("name")  # real db uses "name", spec fixtures "tool"
        if ptype != "tool" and not name:
            continue
        state = data.get("state") if isinstance(data.get("state"), Mapping) else {}
        if name == "question" and (state.get("status") or data.get("status")) in ("running", "pending"):
            return "PENDING-QUESTION"
        break
    outcome = _field(session_row, "idle_outcome", 5)
    if outcome in _OUTCOMES:
        return _OUTCOMES[outcome]
    if outcome is not None:
        return "IDLE-UNKNOWN"
    updated = _field(session_row, "time_updated", 3)
    if updated is None:
        return "IDLE-UNKNOWN"
    try:
        age_ms = now_ms - int(updated)
    except (TypeError, ValueError):
        return "IDLE-UNKNOWN"
    return "STALL" if age_ms > stall_after_sec * 1000 else "RUNNING"


def sanitize_title(title):
    clean = "".join(c if " " <= c != "\x7f" else " " for c in str(title or ""))
    return " ".join(clean.split()) or "-"


def _open(db_path):
    conn = sqlite3.connect(f"{Path(db_path).as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = {"session_v2", "session_part"} - tables
    if missing:
        conn.close()
        raise ValueError(f"missing table(s): {', '.join(sorted(missing))}")
    return conn


def _readback_object(path, label):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"cannot read {label} JSON") from None
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


_FAILURE_RE = re.compile(r"\b(?:fail(?:ed|s|ing|ures?)|errors?)\b")
_USAGE_RE = re.compile(r"\b(?:usage (?:limit|hit)|rate limit|quota (?:exceeded|exhausted)|too many requests)\b")
_DONE_RE = re.compile(r"\b(?:done|completed|success)\b")
_BLOCKED_RE = re.compile(r"\bblocked\b")
_TERMINAL_STATUSES = ("done", "completed", "succeeded", "error", "failed",
                      "blocked", "stopped", "interrupted", "cancelled", "timeout")


def _classify_thread_event(path):
    try:
        event = json.load(sys.stdin) if path == "-" else _readback_object(path, "thread event")
        if not isinstance(event, dict):
            raise ValueError
        status = event.get("status", "")
        pending_count = event.get("pending_count", 0)
        text = event.get("text", "")
        if not isinstance(status, str) or not isinstance(text, str):
            raise ValueError
        if type(pending_count) is not int or pending_count < 0:
            raise ValueError
    except (OSError, ValueError):
        print("ERROR cannot read thread event JSON", file=sys.stderr)
        return 2

    status = status.strip().lower()
    markers = re.sub(r"[-_\s]+", " ", text.lower()).strip()
    if event.get("pending_approval") and status not in _TERMINAL_STATUSES:
        classification = "APPROVAL_PARKED"
    elif pending_count or status in ("question", "pending-question"):
        if (status and status in _TERMINAL_STATUSES) or _FAILURE_RE.search(markers) \
                or _USAGE_RE.search(markers) or _BLOCKED_RE.search(markers):
            classification = "UNCLEAR"
        else:
            classification = "QUESTION"
    elif status in ("done", "completed", "succeeded"):
        if _FAILURE_RE.search(markers) or _BLOCKED_RE.search(markers):
            classification = "UNCLEAR"
        elif _USAGE_RE.search(markers):
            classification = "USAGE_HIT"
        else:
            classification = "DONE"
    elif status in ("interrupted", "cancelled", "timeout", "stopped"):
        classification = "UNCLEAR" if _DONE_RE.search(markers) else "ERROR"
    elif status == "usage_hit":
        classification = "USAGE_HIT"
    elif status == "blocked":
        classification = "UNCLEAR" if _DONE_RE.search(markers) else "BLOCKED"
    elif status in ("error", "failed"):
        if _USAGE_RE.search(markers):
            classification = "USAGE_HIT"
        elif _DONE_RE.search(markers):
            classification = "UNCLEAR"
        else:
            classification = "ERROR"
    elif status in ("running", "working"):
        classification = "UNCLEAR" if _FAILURE_RE.search(markers) else "NONE"
    else:
        classification = "UNCLEAR"
    print(classification)
    return 0


def _lock_thread(stack, thread):
    digest = hashlib.sha256(thread.encode("utf-8")).hexdigest()
    path = Path(tempfile.gettempdir()) / f"factory-supervision-{digest}.lock"
    try:
        lock = stack.enter_context(path.open("a+b"))
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            print("ERROR WATCH_DUPLICATE", file=sys.stderr)
            return False
    except OSError:
        print("ERROR WATCH_LOCK_FAILED", file=sys.stderr)
        return False
    # Keep the file in place so competing processes always lock the same file.
    return True


def _observed(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip().upper() != "UNKNOWN"


def _lane_readback(args):
    try:
        try:
            text = Path(args.ticket).read_text(encoding="utf-8")
            ticket = ticket_fields(text)
        except (OSError, UnicodeError):
            raise ValueError("cannot read ticket") from None
        expected = {field.lower(): ticket[field] for field in ("Harness", "Model", "Effort")}
        if ticket.get("Lane") is not None:
            expected["role"] = ticket["Lane"]
        permission = re.search(r"^Permission:[ \t]*(.*?)[ \t]*$", text, re.M)
        if permission:
            expected["permission"] = permission.group(1)
        for field, value in expected.items():
            if not _observed(value):
                raise ValueError(f"ticket requires {field}")

        evidence = _readback_object(args.t3_evidence, "observer evidence")
        if evidence.get("threadId") != args.thread:
            raise ValueError("observer evidence thread does not match --thread")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    observed = {}
    for field, keys in _T3_FIELDS.items():
        for key in keys:
            value = evidence.get(key)
            if _observed(value):
                observed[field] = value.strip()
                break

    unknown = [field for field in _T3_FIELDS
               if field not in observed and (field != "role" or "role" in expected)]
    mismatches = [field for field, value in expected.items() if field in observed and observed[field] != value]
    verdict = "MISMATCH" if mismatches else "UNKNOWN" if unknown else "MATCH"
    print(f"LANE_READBACK {verdict}")
    if "model" in observed:
        paid_free = "free" if observed["model"].lower().endswith(("-free", ":free")) else "paid"
        print(f"PAID_FREE {paid_free}")
    severity = "DEFECT" if args.enforce else "WARN"
    if unknown:
        print(f"{severity} LANE_UNKNOWN fields={','.join(unknown)}", file=sys.stderr)
    if mismatches:
        print(f"{severity} LANE_MISMATCH fields={','.join(mismatches)}", file=sys.stderr)
    return int(args.enforce and bool(unknown or mismatches))


def _part_order(conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(session_part)")]
    return "time_created DESC, rowid DESC" if "time_created" in cols else "rowid DESC"


def snapshot(conn, limit=20, session_ids=None, stall_after_sec=300, now_ms=None):
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    sql = f"SELECT {', '.join(SESSION_COLS)} FROM session_v2"
    params = []
    if session_ids:
        sql += f" WHERE id IN ({', '.join('?' * len(session_ids))})"
        params += list(session_ids)
    sql += " ORDER BY time_updated DESC LIMIT ?"
    params.append(limit)
    order = _part_order(conn)
    out = []
    for row in conn.execute(sql, params).fetchall():
        sid = _field(row, "id", 0)
        parts = [(r[0], r[1]) for r in conn.execute(
            f"SELECT type, data FROM session_part WHERE session_id=? ORDER BY {order} LIMIT ?",
            (sid, _PART_LIMIT))]
        out.append((classify(row, parts, now_ms, stall_after_sec), sid, _field(row, "title", 1)))
    return out


def _load_state(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"warning: cannot read state file {path}: {e}; starting empty", file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print(f"warning: state file {path} is not a JSON object; starting empty", file=sys.stderr)
        return {}
    return {sid: state for sid, state in data.items() if isinstance(sid, str) and isinstance(state, str)}


def _save_state(path, state):
    tmp = path.with_name(f"{path.name}.tmp")
    try:
        tmp.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:
        print(f"warning: cannot save state file {path}: {e}", file=sys.stderr)
        try:
            tmp.unlink()
        except OSError:
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="Supervision watcher over the OpenCode session db (read-only).")
    ap.add_argument("--db", help="path to opencode.db")
    ap.add_argument("--once", action="store_true", help="print one snapshot and exit")
    ap.add_argument("--limit", type=int, default=20, help="most recent N sessions (default 20)")
    ap.add_argument("--session", action="append", default=[], dest="sessions", metavar="ID",
                    help="filter to session id (repeatable)")
    ap.add_argument("--interval", type=float, default=15, help="loop poll seconds (default 15)")
    ap.add_argument("--stall-after-sec", "--stall-after", type=float, default=300,
                    dest="stall_after_sec", help="idle-outcome-None age over which a session is STALL (default 300)")
    ap.add_argument("--state-file", default=None, metavar="PATH",
                    help="persist last reported state per session to PATH (JSON); emit only on change vs persisted state")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--readback", action="store_true", help="compare T3 lane evidence once")
    ap.add_argument("--ticket", metavar="PATH", help="ticket declaring the expected harness, model and effort")
    mode.add_argument("--classify", metavar="EVENT_JSON", help="classify one thread event; use - for stdin")
    mode.add_argument("--tick", metavar="JOBDIR",
                      help="WP-07 short supervision tick over a job dir; one pass, then end")
    mode.add_argument("--recover", metavar="JOBDIR",
                      help="WP-08 recovery decision for one wp; prints one RECOVERY line")
    ap.add_argument("--wp", metavar="WP", help="with --recover: wp id to evaluate")
    ap.add_argument("--t3-file", metavar="PATH",
                    help="with --tick: recorded `t3 thread show` output to compare with the last tick")
    ap.add_argument("--quiet-sec", type=float, default=TICK_QUIET_SEC, metavar="N",
                    help=f"with --tick: silence window seconds (default {TICK_QUIET_SEC}; "
                         f"declared long command up to {TICK_LONG_COMMAND_SEC})")
    ap.add_argument("--skills", metavar="SESSION",
                    help="prove GSD load from one session: GSD PROVEN (exit 0) or GSD MISSING (exit 1)")
    ap.add_argument("--thread", metavar="ID", help="T3 thread for lane readback or exclusive polling")
    ap.add_argument("--t3-evidence", metavar="JSON", help="observer-supplied T3 lane evidence")
    ap.add_argument("--enforce", action="store_true", help="fail lane readback on mismatches or unknowns")
    args = ap.parse_args(argv)
    if args.skills is not None:
        if not args.skills.strip():
            ap.error("--skills requires a session id")
        if (args.readback or args.classify is not None or args.thread is not None
                or args.tick is not None):
            ap.error("--skills cannot be combined with --readback, --classify, --thread or --tick")
        return _skills_proof(args)
    if args.recover is not None:
        if (args.readback or args.classify is not None or args.thread is not None
                or args.tick is not None or args.once or args.state_file or args.sessions
                or args.ticket or args.t3_evidence or args.enforce):
            ap.error("--recover cannot be combined with other modes")
        if not args.wp:
            ap.error("--recover requires --wp")
        return _recover(args)
    if args.tick is not None:
        if (args.readback or args.classify is not None or args.thread is not None
                or args.once or args.state_file or args.sessions or args.ticket
                or args.t3_evidence or args.enforce):
            ap.error("--tick cannot be combined with --readback, --classify, --thread, "
                     "--once, --state-file, --session, --ticket, --t3-evidence or --enforce")
        if args.quiet_sec <= 0:
            ap.error("--quiet-sec must be > 0")
        return _tick(args)
    if args.readback:
        if not (args.ticket and args.thread and args.t3_evidence):
            ap.error("--readback requires --ticket, --thread and --t3-evidence")
        if args.state_file or args.sessions or args.db:
            ap.error("--readback cannot be combined with --state-file, --session or --db")
        return _lane_readback(args)
    if args.ticket or args.t3_evidence or args.enforce:
        ap.error("lane evidence options require --readback")
    if args.classify is not None:
        if args.thread is not None:
            ap.error("--classify does not use --thread")
        return _classify_thread_event(args.classify)
    if args.thread is not None and (not args.thread.strip() or args.once or len(args.sessions) != 1):
        ap.error("polling a --thread requires a thread ID and one --session")
    if args.limit < 1:
        ap.error("--limit must be >= 1")
    if args.interval < 0:
        ap.error("--interval must be >= 0")

    with ExitStack() as stack:
        if args.thread is not None and not _lock_thread(stack, args.thread):
            return 2
        return _watch_db(args)


def _watch_db(args):
    state_path = Path(args.state_file).expanduser() if args.state_file else None
    if state_path is not None:
        if not state_path.parent.is_dir():
            print(f"error: state file parent directory does not exist: {state_path.parent}", file=sys.stderr)
            return 2
        if state_path.is_dir():
            print(f"error: state file is a directory: {state_path}", file=sys.stderr)
            return 2
    last = _load_state(state_path) if state_path is not None else {}

    db = Path(args.db or DEFAULT_DB).expanduser()
    if not db.is_file():
        print(f"error: database not found: {db}", file=sys.stderr)
        return 2
    try:
        conn = _open(db)
    except (sqlite3.Error, ValueError) as e:
        print(f"error: cannot open database {db}: {e}", file=sys.stderr)
        return 2
    try:
        failures = 0
        while True:
            try:
                events = snapshot(conn, args.limit, args.sessions or None, args.stall_after_sec)
            except sqlite3.Error:
                failures += 1
                if args.once or failures == _READ_FAILURE_LIMIT:
                    detail = "" if args.once else f" after {failures} consecutive attempts"
                    print(f"ERROR WATCH_READ_FAILED{detail}", file=sys.stderr)
                    return 2
                time.sleep(args.interval)
                continue
            failures = 0
            changed = False
            for state, sid, title in events:
                if last.get(sid) != state:
                    line = f"EVENT {state}"
                    if args.thread is None:
                        line += f" {sid} {sanitize_title(title)}"
                    print(line, flush=True)
                    last[sid] = state
                    changed = True
            if state_path is not None and (changed or args.once):
                _save_state(state_path, last)
            if args.once:
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        if state_path is not None:
            _save_state(state_path, last)
        return 0
    finally:
        conn.close()


# --- WP-07: --tick, the five-minute supervision tick -------------------------

TICK_QUIET_SEC = 300
TICK_LONG_COMMAND_SEC = 900  # declared long command: the 15-min bound
RECOVERY_BOUND_SEC = 24 * 60 * 60  # 24 minutes, ticket WP-08
APPROVAL_PARK_BOUND_SEC = 60  # approval-parked lane: interrupt within 60 s
APPROVAL_PARK_RUNTIME = 'auto-accept-edits'  # a runtime that cannot ask
_KNOWN_PROVIDER_MODELS = {
    'opencode': ['opencode/qwen3-coder-free', 'opencode/iceman-free', 'opencode/muse-ember-1.1-free'],
    'nvidia': ['nvidia/qwen/qwen4-35b-a3b', 'nvidia/stepfun-ai/step-5-preview'],
    'openrouter': ['openrouter/qwen/qwen3-coder:free'],
}


def _provider_of_model(model):
    name = str(model or '').strip().lower()
    return name.split('/', 1)[0] if '/' in name else ''


def _is_ember(events, wp):
    for ev in events:
        if ev.get('wp') != wp:
            continue
        if ev.get('type') == 'dispatched':
            model = str(ev.get('model') or '').lower()
            lane = str(ev.get('lane') or '').lower()
            role = str(ev.get('role') or '').lower()
            owner = str(ev.get('owner') or '').lower()
            if 'ember' in model or lane == 'orchestrator' or role == 'orchestrator' or owner == 'ember':
                return True
    return False


def _is_pi_or_checker(events, wp):
    for ev in events:
        if ev.get('wp') != wp or ev.get('type') != 'dispatched':
            continue
        lane = str(ev.get('lane') or '').lower()
        role = str(ev.get('role') or '').lower()
        harness = str(ev.get('harness') or '').lower()
        if lane in ('pi', 'checker') or role in ('pi', 'checker') or harness == 'pi':
            return True
    return False


def _last_dispatched_model(events, wp):
    model = ''
    for ev in events:
        if ev.get('wp') == wp and ev.get('type') == 'dispatched':
            model = str(ev.get('model') or '')
    return model


def _restart_count(events, wp):
    return sum(1 for ev in events if ev.get('wp') == wp and ev.get('type') == 'restart')


def _duplicate_opened(events, wp):
    return any(ev.get('wp') == wp and ev.get('type') == 'duplicate_opened' for ev in events)


def _pick_other_provider(model, ember=False):
    cur = _provider_of_model(model)
    if ember:
        return cur, model
    for prov, models in _KNOWN_PROVIDER_MODELS.items():
        if prov == cur:
            continue
        for cand in models:
            if 'ember' in cand.lower():
                continue
            return prov, cand
    for prov, models in _KNOWN_PROVIDER_MODELS.items():
        if prov != cur:
            continue
        for cand in models:
            if cand.lower() != str(model or '').lower():
                return prov, cand
    return cur, model


def recovery_plan(events, wp, now_ts=None, bound_sec=RECOVERY_BOUND_SEC):
    """Pure recovery decision for one wp.

    Actions: none | restart | wait | duplicate | new_thread_same_role | stop.
    Never duplicates Ember. Bound is measured from the first quiet event.
    """
    if now_ts is None:
        now_ts = time.time()
    if isinstance(now_ts, datetime):
        now_ts = now_ts.timestamp()
    wp_events = [ev for ev in events if ev.get('wp') == wp]
    quiets = [ev for ev in wp_events if ev.get('type') == 'quiet']
    restarts = [ev for ev in wp_events if ev.get('type') == 'restart']
    dup = _duplicate_opened(wp_events, wp)
    model = _last_dispatched_model(wp_events, wp)
    provider = _provider_of_model(model)
    ember = _is_ember(wp_events, wp)
    pi_checker = _is_pi_or_checker(wp_events, wp)
    first_quiet_ts = None
    if quiets:
        dt = heartbeat.stamp_time(quiets[0].get('ts'))
        if dt is not None:
            first_quiet_ts = dt.timestamp()
    age = (now_ts - first_quiet_ts) if first_quiet_ts is not None else 0
    exceeded = bool(first_quiet_ts is not None and age > bound_sec)
    base = {
        'wp': wp, 'action': 'none', 'ember': ember, 'pi_checker': pi_checker,
        'quiet_count': len(quiets), 'restart_count': len(restarts),
        'duplicate': False, 'other_provider': False,
        'provider': provider, 'model': model,
        'exceeded_bound': exceeded, 'failure_card': False,
        'bound_sec': bound_sec,
    }
    if not quiets:
        return base
    if dup and len(quiets) >= 3:
        base.update({'action': 'stop', 'failure_card': True,
                     'exceeded_bound': exceeded or True})
        return base
    if len(restarts) == 0:
        base['action'] = 'restart'
        return base
    if len(quiets) < 2:
        base['action'] = 'wait'
        return base
    if ember:
        base.update({'action': 'new_thread_same_role', 'duplicate': False,
                     'other_provider': False})
        return base
    other_provider, other_model = _pick_other_provider(model, ember=False)
    base.update({
        'action': 'duplicate', 'duplicate': True,
        'other_provider': other_provider != provider,
        'provider': other_provider, 'model': other_model,
    })
    if exceeded and dup:
        base.update({'action': 'stop', 'failure_card': True})
    return base


def approval_park_plan(parked_since_ts, now_ts, restarts=0, duplicate_parked=False,
                       bound_sec=APPROVAL_PARK_BOUND_SEC, interrupted=False):
    """Pure plan for a lane parked on a T3 approval card.

    A restart re-runs the same tool call and shows a second card, so it is
    never allowed: interrupt at first sight, then duplicate on a runtime that
    cannot ask; if the duplicate parks too, stop with a Failure Card.
    """
    age = now_ts - parked_since_ts
    plan = {'action': 'interrupt', 'restart_allowed': False,
            'exceeded_bound': age > bound_sec, 'failure_card': False,
            'runtime': '', 'restart_count': restarts, 'bound_sec': bound_sec}
    if duplicate_parked:
        plan.update(action='stop', failure_card=True)
    elif interrupted:
        plan.update(action='duplicate', runtime=APPROVAL_PARK_RUNTIME)
    return plan


def _approval_parked_plans(events, now_ts):
    """{wp: plan} for each wp that has an approval_parked event still needing action."""
    plans = {}
    for wp in sorted({ev.get('wp') for ev in events if ev.get('type') == 'approval_parked' and ev.get('wp')}):
        wp_events = [ev for ev in events if ev.get('wp') == wp]
        parked = [i for i, ev in enumerate(wp_events) if ev.get('type') == 'approval_parked']
        dup = [i for i, ev in enumerate(wp_events) if ev.get('type') == 'duplicate_opened']
        first_dup = dup[0] if dup else None
        duplicate_parked = first_dup is not None and any(i > first_dup for i in parked)
        last = parked[-1]
        interrupted = any(ev.get('type') == 'interrupted' for ev in wp_events[last:])
        if not interrupted and first_dup is not None and not duplicate_parked:
            continue  # a duplicate is running and has not parked: nothing to plan
        dt = heartbeat.stamp_time(wp_events[last].get('ts'))
        since = dt.timestamp() if dt is not None else now_ts
        plans[wp] = approval_park_plan(since, now_ts, restarts=_restart_count(events, wp),
                                       duplicate_parked=duplicate_parked,
                                       interrupted=interrupted or (first_dup is not None and not duplicate_parked))
    return plans


def _tick_iso():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _open_rounds(events):
    """wp ids with a dispatched event and no accepted/rejected after it."""
    state = {}
    for ev in events:
        wp = ev.get('wp')
        if not wp:
            continue
        if ev.get('type') == 'dispatched':
            state[wp] = True
        elif ev.get('type') in ('accepted', 'rejected'):
            state[wp] = False
    return sorted(wp for wp, is_open in state.items() if is_open)


def _last_activity(events):
    """Newest ts among non-quiet events; None when none parse."""
    newest = None
    for ev in events:
        if ev.get('type') == 'quiet':
            continue
        dt = heartbeat.stamp_time(ev.get('ts'))
        if dt is not None and (newest is None or dt > newest):
            newest = dt
    return newest


def _quiet_episode_pending(events, wps):
    """Open wps with no quiet event since the last non-quiet activity."""
    anchor = _last_activity(events)
    quieted = set()
    for ev in events:
        if ev.get('type') != 'quiet':
            continue
        if anchor is None:
            quieted.add(ev.get('wp'))  # no activity anchor: any quiet covers it
        else:
            dt = heartbeat.stamp_time(ev.get('ts'))
            if dt is not None and dt > anchor:
                quieted.add(ev.get('wp'))
    return [wp for wp in wps if wp not in quieted]


def _db_active(db_path, quiet_sec, now_s):
    """OpenCode leg: True/False when the local db shows an OpenCode session
    actively running or asking, updated inside the quiet window; None when
    the db is missing or unusable (the leg then does not judge)."""
    if not db_path.is_file():
        return None
    try:
        conn = _open(db_path)
    except (sqlite3.Error, ValueError):
        return None
    try:
        events = snapshot(conn, 50, None, quiet_sec, int(now_s * 1000))
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return any(state in ('RUNNING', 'PENDING-QUESTION')
               for state, _sid, _title in events)


def _pi_leg(jobdir, t3_file):
    """Pi leg: compare the recorded `t3 thread show` output between two
    ticks. Recorded inputs/outputs only — this tick never calls T3.
    Returns 'unobserved' (no --t3-file), 'unchanged' or 'changed'."""
    if t3_file is None:
        return 'unobserved'
    path = Path(t3_file).expanduser()
    current = path.read_text(encoding='utf-8', errors='replace').strip()
    last_path = Path(jobdir) / 't3_last.txt'
    if last_path.is_file():
        previous = last_path.read_text(encoding='utf-8', errors='replace').strip()
        verdict = 'changed' if current != previous else 'unchanged'
    else:
        verdict = 'unobserved'  # first observation: no previous record
    tmp = last_path.with_name(last_path.name + '.tmp')
    tmp.write_text(current, encoding='utf-8')
    os.replace(tmp, last_path)
    return verdict


def _recover(args):
    jobdir = Path(args.recover).expanduser()
    if not jobdir.is_dir():
        print(f'error: job dir missing: {jobdir}', file=sys.stderr)
        return 2
    try:
        events = store.read_events(jobdir)
    except (OSError, ValueError) as exc:
        print(f'RECOVERY ERROR events log: {exc}', file=sys.stderr)
        return 2
    plan = recovery_plan(events, args.wp, now_ts=time.time())
    # lane id from last dispatch
    lane_id = ''
    for ev in events:
        if ev.get('wp') == args.wp and ev.get('type') == 'dispatched':
            lane_id = ev.get('thread_id') or ev.get('lane_id') or lane_id
    msg = (f"RECOVERY wp={plan['wp']} action={plan['action']} lane={lane_id or '-'} "
           f"quiet={plan['quiet_count']} restarts={plan['restart_count']} "
           f"ember={'true' if plan['ember'] else 'false'} "
           f"duplicate={'true' if plan['duplicate'] else 'false'} "
           f"other_provider={'true' if plan['other_provider'] else 'false'} "
           f"provider={plan['provider'] or '-'} model={plan['model'] or '-'} "
           f"exceeded_bound={'true' if plan['exceeded_bound'] else 'false'} "
           f"failure_card={'true' if plan['failure_card'] else 'false'}")
    print(msg)
    if plan['action'] == 'restart':
        print(f"MESSAGE muse lane={lane_id or args.wp} ready=restart-needed (one restart, t3_thread_send mode restart)")
    elif plan['action'] == 'duplicate':
        print(f"MESSAGE muse lane={lane_id or args.wp} ready=duplicate-needed provider={plan['provider']} model={plan['model']}")
    elif plan['action'] == 'new_thread_same_role':
        print(f"MESSAGE muse lane={lane_id or args.wp} ready=new-thread-same-role (Ember never duplicated)")
    elif plan['action'] == 'stop':
        print(f"MESSAGE muse lane={lane_id or args.wp} ready=stop-failure-card")
    return 0


def _tick(args):
    jobdir = Path(args.tick).expanduser()
    if not jobdir.is_dir():
        print(f'error: job dir missing: {jobdir}', file=sys.stderr)
        return 2
    try:
        events = store.read_events(jobdir)
    except (OSError, ValueError) as exc:
        print(f'TICK ERROR events log: {exc}', file=sys.stderr)
        return 2
    try:
        pi = _pi_leg(jobdir, args.t3_file)
    except OSError as exc:
        print(f'TICK ERROR t3 file: {exc}', file=sys.stderr)
        return 2
    now = time.time()
    quiet_sec = args.quiet_sec
    wps = _open_rounds(events)
    db_path = Path(args.db or DEFAULT_DB).expanduser()
    db_active = _db_active(db_path, quiet_sec, now)
    parked_plans = _approval_parked_plans(events, now)
    quiet_wps = []
    if wps and not db_active:
        if db_active is None:
            print(f'warning: db leg unavailable ({db_path}); event rule alone',
                  file=sys.stderr)
        anchor = _last_activity(events)
        if anchor is None or (now - anchor.timestamp()) > quiet_sec:
            quiet_wps = _quiet_episode_pending(events, wps)
            try:
                for wp in quiet_wps:
                    store.append(jobdir, {'type': 'quiet', 'wp': wp,
                                          'ts': _tick_iso(),
                                          'note': f'no new events {quiet_sec:g}s'})
            except OSError as exc:
                print(f'TICK ERROR cannot write quiet event: {exc}', file=sys.stderr)
                return 2
            # WP-08: surface recovery-ready message for each quiet lane.
            for wp in quiet_wps:
                if wp in parked_plans:
                    continue  # approval-parked: never a restart message
                lane_id = ''
                for ev in events:
                    if ev.get('wp') == wp and ev.get('type') == 'dispatched':
                        lane_id = ev.get('thread_id') or ev.get('lane_id') or lane_id
                plan = recovery_plan(store.read_events(jobdir), wp, now_ts=now)
                print(f"MESSAGE muse lane={lane_id or wp} wp={wp} action={plan['action']} ready=1")
    # Approval card parked: interrupt at first sight, never restart, no quiet wait.
    for wp, plan in parked_plans.items():
        lane_id = ''
        for ev in events:
            if ev.get('wp') == wp and ev.get('type') == 'dispatched':
                lane_id = ev.get('thread_id') or ev.get('lane_id') or lane_id
        extra = f" runtime={plan['runtime']}" if plan['runtime'] else ''
        print(f"MESSAGE muse lane={lane_id or wp} wp={wp} action={plan['action']}{extra} "
              f"exceeded_bound={int(plan['exceeded_bound'])} failure_card={int(plan['failure_card'])} "
              f"reason=approval-parked ready=1")
    cooling = sum(1 for ev in events if ev.get('type') == 'usage_hit')
    _save_state(jobdir / 'tick.state',
                {'ts': _tick_iso(), 'lanes': len(wps), 'quiet': len(quiet_wps),
                 'cooling': cooling, 'pi': pi, 'quiet_sec': quiet_sec})
    print(f'TICK ok lanes={len(wps)} quiet={len(quiet_wps)} cooling={cooling} pi={pi}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
