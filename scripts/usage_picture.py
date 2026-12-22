#!/usr/bin/env python3
"""Predispatch usage picture: Claude + Codex percent used and reset times.

Real local sources only, T3 first:
- Claude: ~/.t3/caches/claudeAgent.json -> usageLimits.windows
  (five_hour/seven_day, usedPercent, resetsAt; checkedAt top/usageLimits)
- Codex: ~/.t3/caches/codex.json -> usageLimits.windows
  (primary/secondary, usedPercent, resetsAt; checkedAt)
Fallbacks when the T3 cache is missing/unreadable:
- Claude: ~/.claude.json -> cachedUsageUtilization (fetchedAtMs +
  utilization.five_hour/seven_day, utilization_precise, resets_at)
- Codex: latest ~/.codex/sessions/**/rollout-*.jsonl rate_limits
  (primary=5h, secondary=week, used_percent, resets_at epoch)

Freshness: age of checkedAt/fetchedAtMs vs now, 15-minute threshold
(a source with no timestamp falls back to its file mtime as as_of).
A window is STALE when that age exceeds 15 minutes or its reset has
already passed. Missing/unparseable data stays UNKNOWN - never invented.

Default mode prints one line per window (used, remaining, reset, as_of,
age, FRESH/STALE/UNKNOWN) plus one summary line per model
(ready / COOLING until HH:MM UTC / UNKNOWN); exit 0 if at least one
model is known, else 2. --json emits the same data structured.
--guard mode: ALLOW|BLOCK|UNKNOWN lines per window, BLOCK at >=90%
on a FRESH window; exit 3 if any BLOCK, else 4 if any UNKNOWN, else 0.
--guard --provider <name> judges only that provider's windows.
Percentages only in --guard mode - no account ids, tokens, sessions.
"""
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

STALE_AFTER_SECONDS = 15 * 60

_WINDOWS = {
    "claude": ("five_hour", "seven_day"),
    "codex": ("primary_5h", "secondary_week"),
}

_T3_ALIASES = {
    "claude": {"five_hour": "five_hour", "seven_day": "seven_day"},
    "codex": {
        "primary": "primary_5h", "primary_5h": "primary_5h",
        "secondary": "secondary_week", "secondary_week": "secondary_week",
    },
}


def _parse_reset(value):
    """Parse a timestamp to aware UTC; None when missing/unparseable.

    Handles ISO strings (trailing Z, offsets, naive=UTC), epoch seconds
    and epoch milliseconds.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        try:
            ts = float(value) / 1000 if abs(value) >= 1e11 else float(value)
            return datetime.fromtimestamp(ts, timezone.utc)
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
                num = float(text)
                ts = num / 1000 if abs(num) >= 1e11 else num
                return datetime.fromtimestamp(ts, timezone.utc)
            except (OverflowError, OSError, ValueError):
                return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _mtime_as_of(path):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except Exception:
        return None


def _t3_picture_full(home, filename, provider):
    """(pic, path, as_of) from a T3 cache, or (None, path-or-None, as_of)."""
    path = (Path.home() if home is None else Path(home)) / ".t3" / "caches" / filename
    if not path.is_file():
        return None, None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        limits = data.get("usageLimits") or {}
        windows = limits.get("windows") or []
    except Exception:
        return None, path, None
    as_of = _parse_reset(limits.get("checkedAt") or data.get("checkedAt"))
    out = {}
    for w in windows:
        if not isinstance(w, dict):
            continue
        window = _T3_ALIASES[provider].get(str(w.get("id", "")).strip())
        if window and w.get("usedPercent") is not None:
            out[window] = (w["usedPercent"], w.get("resetsAt"))
    if not out:
        return None, path, as_of
    return out, path, as_of


def _claude_picture_full(home):
    """(pic, path, as_of): T3 claudeAgent cache, else ~/.claude.json."""
    pic, path, as_of = _t3_picture_full(home, "claudeAgent.json", "claude")
    if pic:
        return pic, path, as_of
    path = (Path.home() if home is None else Path(home)) / ".claude.json"
    if not path.is_file():
        return None, None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cached = data["cachedUsageUtilization"]
        util = cached["utilization"]
    except Exception:
        return None, path, None
    out = {}
    for key in ("five_hour", "seven_day"):
        w = util.get(key)
        if w:
            out[key] = (w.get("utilization_precise", w.get("utilization")), w.get("resets_at"))
    if not out:
        return None, path, None
    as_of = _parse_reset(cached.get("fetchedAtMs")) or _mtime_as_of(path)
    return out, path, as_of


def _codex_picture_full(home):
    """(pic, path, as_of): T3 codex cache, else latest session rate_limits."""
    pic, path, as_of = _t3_picture_full(home, "codex.json", "codex")
    if pic:
        return pic, path, as_of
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
        return None, None, None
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
    if not out:
        return None, best_path, None
    return out, best_path, _mtime_as_of(best_path)


def claude_picture(home=None):
    return _claude_picture_full(home)[0]


def codex_picture(home=None):
    return _codex_picture_full(home)[0]


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _used_out(value):
    num = _num(value)
    if num is None:
        return None
    return int(num) if float(num).is_integer() and isinstance(value, int) else num


def _remaining(used):
    if used is None:
        return None
    left = 100 - used
    return int(left) if isinstance(used, int) else round(left, 4)


def _age_text(age_seconds):
    if age_seconds is None:
        return "?"
    age = max(0, int(age_seconds))
    if age >= 3600:
        return f"{age // 3600}h{age % 3600 // 60:02d}m"
    if age >= 60:
        return f"{age // 60}m"
    return f"{age}s"


def _picture(home=None, now=None):
    """Structured picture for both providers at `now` (default: utcnow)."""
    now = now or datetime.now(timezone.utc)
    providers = {}
    for prov, fn in (("claude", _claude_picture_full), ("codex", _codex_picture_full)):
        pic, path, as_of = fn(home)
        age = (now - as_of).total_seconds() if as_of else None
        source_fresh = age is not None and age <= STALE_AFTER_SECONDS
        windows = {}
        for window in _WINDOWS[prov]:
            entry = pic.get(window) if pic else None
            used = _used_out(entry[0]) if entry else None
            reset_dt = _parse_reset(entry[1]) if entry else None
            if used is None or reset_dt is None:
                status = "UNKNOWN"
            elif not source_fresh or reset_dt <= now:
                status = "STALE"
            else:
                status = "FRESH"
            windows[window] = {
                "used": used,
                "remaining": _remaining(used),
                "reset": entry[1] if entry else None,
                "status": status,
                "fresh": status == "FRESH",
                "_raw_pct": entry[0] if entry else None,
                "_reset_dt": reset_dt,
            }
        providers[prov] = {
            "source": str(path) if path else None,
            "as_of": as_of.isoformat() if as_of else None,
            "age_seconds": int(age) if age is not None else None,
            "fresh": source_fresh,
            "windows": windows,
        }
    return providers


def _model_known(prov_data, now):
    windows = prov_data["windows"]
    return all(w["status"] == "FRESH" for w in windows.values())


def _model_status(prov_data, now):
    if not _model_known(prov_data, now):
        return "UNKNOWN"
    cooling_until = None
    for w in prov_data["windows"].values():
        if w["used"] is not None and w["used"] >= 90:
            if cooling_until is None or w["_reset_dt"] > cooling_until:
                cooling_until = w["_reset_dt"]
    if cooling_until is not None:
        return f"COOLING until {cooling_until.strftime('%H:%M')}"
    return "ready"


def _guard(home=None, provider=None, now=None):
    provider = str(provider).lower() if provider is not None else None
    if provider and provider not in _WINDOWS:
        print(f"UNKNOWN {provider} ? resets ?")
        return 4
    now = now or datetime.now(timezone.utc)
    pictures = _picture(home, now)
    blocked = unknown = False
    for prov, names in _WINDOWS.items():
        if provider and prov != provider:
            continue
        for window in names:
            w = pictures[prov]["windows"][window]
            if w["status"] != "FRESH":
                print(f"UNKNOWN {prov} {window} ? resets ?")
                unknown = True
                continue
            status = "BLOCK" if w["used"] >= 90 else "ALLOW"
            blocked = blocked or status == "BLOCK"
            print(f"{status} {prov} {window} {w['_raw_pct']}% resets {w['reset'] or '?'}")
    return 3 if blocked else 4 if unknown else 0


def _print_picture(pictures, now):
    known = 0
    for prov in ("claude", "codex"):
        data = pictures[prov]
        for window, w in data["windows"].items():
            used = f"{w['used']}%" if w["used"] is not None else "?"
            remaining = f"{w['remaining']}%" if w["remaining"] is not None else "?"
            print(
                f"{prov} {window} used={used} remaining={remaining} "
                f"reset={w['reset'] or '?'} as_of={data['as_of'] or '?'} "
                f"age={_age_text(data['age_seconds'])} {w['status']}")
    for prov in ("claude", "codex"):
        status = _model_status(pictures[prov], now)
        print(f"{prov}: {status}")
        known += status != "UNKNOWN"
    return 0 if known else 2


def _json_picture(pictures, now):
    providers = {}
    for prov, data in pictures.items():
        windows = {}
        for window, w in data["windows"].items():
            windows[window] = {
                "used": w["used"],
                "remaining": w["remaining"],
                "reset": w["reset"],
                "status": w["status"],
                "fresh": w["fresh"],
            }
        providers[prov] = {
            "as_of": data["as_of"],
            "age_seconds": data["age_seconds"],
            "fresh": data["fresh"],
            "source": data["source"],
            "windows": windows,
        }
    print(json.dumps({"providers": providers}, indent=2))
    return 0 if any(_model_known(pictures[p], now) for p in pictures) else 2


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
    pictures = _picture(home, now)
    if "--json" in argv:
        return _json_picture(pictures, now)
    return _print_picture(pictures, now)


if __name__ == "__main__":
    sys.exit(main())
