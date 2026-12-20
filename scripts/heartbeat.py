"""Health is a fresh timestamp, not silence.

One freshness rule for every consumer (this CLI and board.py status): read
the 'Updated: <ISO>' stamp from the STATE file FIRST; fall back to the file
mtime only when the stamp is missing or unparseable.
"""
import re, sys, time
from datetime import datetime, timezone
from pathlib import Path

UPDATED_RE = re.compile(r'^[ \t]*Updated[ \t]*:[ \t]*(\S+)[ \t]*$', re.M)


def updated_stamp(path):
    """Raw 'Updated: <ISO>' value from the STATE file text; None if absent."""
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except (OSError, UnicodeError):
        return None
    m = UPDATED_RE.search(text)
    return m.group(1).strip() if m else None


def stamp_time(stamp):
    """ISO stamp -> aware UTC datetime; None when missing/unparseable."""
    s = str(stamp or '').strip().strip('`"\'')
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def state_freshness(path, now=None):
    """(stamp, age_minutes): the freshness point is the STATE 'Updated' stamp
    when present and parseable, else the file mtime rendered as ISO."""
    now = time.time() if now is None else now
    stamp = updated_stamp(path)
    dt = stamp_time(stamp)
    if dt is None:
        dt = datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc)
        stamp = dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    return stamp, (now - dt.timestamp()) / 60


def state_age_minutes(path, now=None):
    return state_freshness(path, now)[1]


def is_stale(path, max_age_minutes=30, now=None):
    return state_age_minutes(path, now) > max_age_minutes


def status(path, max_age_minutes=30, now=None):
    if not Path(path).exists():
        return 'MISSING'
    return 'STALE' if is_stale(path, max_age_minutes, now) else 'FRESH'


if __name__ == '__main__':
    state = status(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 30)
    print(state)
    sys.exit({'FRESH': 0, 'STALE': 1, 'MISSING': 2}[state])
