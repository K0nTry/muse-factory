#!/usr/bin/env python3
"""Predispatch usage picture: Claude + Codex percent used and reset times.

Real local sources only:
- Claude: ~/.claude.json -> cachedUsageUtilization.utilization
  (five_hour / seven_day, utilization_precise percent, resets_at ISO)
- Codex: latest ~/.codex/sessions/**/rollout-*.jsonl event payload
  rate_limits (primary=5h window, secondary=week, used_percent, resets_at epoch)

Prints percentages only in --guard mode - no account ids, tokens, or
session content. Default mode prints one line per model: ready,
COOLING until HH:MM (UTC, any window >=90%), or UNKNOWN; exit 0 if at
least one model is known, else 2.
--guard mode: ALLOW|BLOCK|UNKNOWN lines per window, BLOCK at >=90%;
exit 3 if any BLOCK, else 4 if any UNKNOWN, else 0.
--guard --provider <name> judges only that provider's windows.
"""
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _claude_picture_full(home=None):
    path = (Path.home() if home is None else Path(home)) / ".claude.json"
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        util = data["cachedUsageUtilization"]["utilization"]
    except Exception:
        return None, path
    out = {}
    for key in ("five_hour", "seven_day"):
        w = util.get(key)
        if w:
            out[key] = (w.get("utilization_precise", w.get("utilization")), w.get("resets_at"))
    return (out or None), path


def claude_picture(home=None):
    return _claude_picture_full(home)[0]


def _codex_picture_full(home=None):
    home = Path.home() if home is None else Path(home)
    files = sorted(
        glob.glob(str(home / ".codex" / "sessions" / "**" / "*.jsonl"), recursive=True),
        key=lambda p: Path(p).stat().st_mtime, reverse=True)
    best = None
    best_path = None
    for path in files[:5]:
        for line in open(path, encoding="utf-8", errors="replace"):
            if "rate_limits" in line:
                try:
                    rl = json.loads(line).get("payload", {}).get("rate_limits")
                except Exception:
                    continue
                if rl:
                    best = rl
        if best:
            best_path = Path(path)
            break
    if not best:
        return None, None
    out = {}
    for name, key in (("primary_5h", "primary"), ("secondary_week", "secondary")):
        w = best.get(key)
        if w and w.get("used_percent") is not None:
            reset = w.get("resets_at")
            try:
                iso = datetime.fromtimestamp(reset, timezone.utc).isoformat() if reset else None
            except Exception:
                iso = str(reset) if reset is not None else None
            out[name] = (w["used_percent"], iso)
    return (out or None), best_path


def codex_picture(home=None):
    return _codex_picture_full(home)[0]


def _parse_reset(value):
    """Parse resets_at to aware UTC; None when missing/unparseable.

    Handles ISO strings (trailing Z, offsets, naive=UTC) and epoch seconds.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            try:
                return datetime.fromtimestamp(float(text), timezone.utc)
            except (OverflowError, OSError, ValueError):
                return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _source_stale(path, now):
    if path is None:
        return False
    try:
        mtime = path.stat().st_mtime
    except Exception:
        return True
    return (now.timestamp() - mtime) > 24 * 3600


_WINDOWS = {
    "claude": ("five_hour", "seven_day"),
    "codex": ("primary_5h", "secondary_week"),
}


def _guard(home=None, provider=None):
    provider = str(provider).lower() if provider is not None else None
    if provider and provider not in _WINDOWS:
        print(f"UNKNOWN {provider} ? resets ?")
        return 4
    claude_pic, claude_path = (
        _claude_picture_full(home) if provider in (None, "claude") else (None, None))
    codex_pic, codex_path = (
        _codex_picture_full(home) if provider in (None, "codex") else (None, None))
    pictures = {"claude": claude_pic, "codex": codex_pic}
    sources = {"claude": claude_path, "codex": codex_path}
    now = datetime.now(timezone.utc)
    blocked = unknown = False
    for prov, names in _WINDOWS.items():
        if provider and prov != provider:
            continue
        pic = pictures[prov]
        stale_source = _source_stale(sources[prov], now)
        for window in names:
            entry = pic.get(window) if pic else None
            pct = entry[0] if entry else None
            try:
                value = float(pct)
            except (TypeError, ValueError):
                print(f"UNKNOWN {prov} {window} ? resets ?")
                unknown = True
                continue
            reset_dt = _parse_reset(entry[1] if entry else None)
            if stale_source or reset_dt is None or reset_dt <= now:
                print(f"UNKNOWN {prov} {window} ? resets ?")
                unknown = True
                continue
            status = "BLOCK" if value >= 90 else "ALLOW"
            blocked = blocked or status == "BLOCK"
            print(f"{status} {prov} {window} {pct}% resets {entry[1] or '?'}")
    return 3 if blocked else 4 if unknown else 0


def _model_status(pic, path, windows, now):
    """One-line status for a model, mirroring _guard's UNKNOWN rules."""
    if not pic or _source_stale(path, now):
        return "UNKNOWN", False
    cooling_until = None
    for window in windows:
        entry = pic.get(window)
        pct = entry[0] if entry else None
        try:
            value = float(pct)
        except (TypeError, ValueError):
            return "UNKNOWN", False
        reset_dt = _parse_reset(entry[1] if entry else None)
        if reset_dt is None or reset_dt <= now:
            return "UNKNOWN", False
        if value >= 90 and (cooling_until is None or reset_dt > cooling_until):
            cooling_until = reset_dt
    if cooling_until is not None:
        return f"COOLING until {cooling_until.strftime('%H:%M')}", True
    return "ready", True


def main(argv=None, home=None):
    if argv is None:
        argv = sys.argv[1:]
    if "--guard" in argv:
        provider = None
        for i, arg in enumerate(argv):
            if arg == "--provider" and i + 1 < len(argv):
                provider = argv[i + 1]
            elif arg.startswith("--provider="):
                provider = arg.split("=", 1)[1]
        return _guard(home, provider)
    now = datetime.now(timezone.utc)
    known = 0
    for label, fn in (("claude", _claude_picture_full), ("codex", _codex_picture_full)):
        pic, path = fn(home)
        status, is_known = _model_status(pic, path, _WINDOWS[label], now)
        print(f"{label}: {status}")
        known += is_known
    return 0 if known else 2


if __name__ == "__main__":
    sys.exit(main())
