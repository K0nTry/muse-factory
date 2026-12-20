"""Per-job events log: append-only, hash-chained, atomic, locked.

events.jsonl lives at <jobdir>/events.jsonl. Every line is one JSON event
carrying `prev`: the sha256 of the previous line's raw text (the first line
carries the genesis hash), so the log is tamper-evident end to end.

append() takes a per-job advisory lock (msvcrt on Windows, fcntl elsewhere —
both are released by the OS when the process dies, so an interrupted writer
can never wedge the job), reads the current log, and rewrites it through a
temp file + os.replace(): an interrupted write leaves the old file or the new
file, never half. verify() re-checks the chain from genesis and returns a
strict bool; it never raises on content problems.

The lock is reentrant within one process (board.py holds it for a whole
writing command and appends events inside); it is advisory and per jobdir.
"""
import hashlib
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

GENESIS = '0' * 64
_LOCK_WAIT = 60.0
_HELD = set()

if sys.platform == 'win32':
    import msvcrt

    def _grab(fh):
        deadline = time.monotonic() + _LOCK_WAIT
        while True:
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError('events lock busy for over 60s')
                time.sleep(0.02)

    def _release(fh):
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _grab(fh):
        deadline = time.monotonic() + _LOCK_WAIT
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError('events lock busy for over 60s')
                time.sleep(0.02)

    def _release(fh):
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _chain_hash(line):
    return hashlib.sha256(line.encode('utf-8')).hexdigest()


def _read_lines(path):
    if not path.exists():
        return []
    text = path.read_text(encoding='utf-8', errors='replace')
    return text.splitlines()


def _atomic_write(path, content):
    fd, tmp = tempfile.mkstemp(prefix='events-', suffix='.tmp',
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextmanager
def lock(jobdir):
    """Per-job advisory lock; reentrant within this process."""
    job = Path(jobdir)
    job.mkdir(parents=True, exist_ok=True)
    key = str(job.resolve())
    if key in _HELD:
        yield
        return
    fh = open(job / 'events.lock', 'a+b')
    try:
        _grab(fh)
    except BaseException:
        fh.close()
        raise
    _HELD.add(key)
    try:
        yield
    finally:
        _HELD.discard(key)
        try:
            _release(fh)
        finally:
            fh.close()


def append(jobdir, event):
    """Append one event dict under the job lock. `prev` is managed here: any
    caller-supplied `prev` key is overwritten with the chain value."""
    if not isinstance(event, dict):
        raise TypeError('event must be a dict')
    job = Path(jobdir)
    with lock(job):
        path = job / 'events.jsonl'
        lines = _read_lines(path)
        record = dict(event)
        record['prev'] = _chain_hash(lines[-1]) if lines else GENESIS
        line = json.dumps(record, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'))
        content = ''.join(l + '\n' for l in lines) + line + '\n'
        _atomic_write(path, content)


def verify_detail(jobdir):
    """(ok, bad_line_number_or_None, message). Never raises on content."""
    try:
        path = Path(jobdir) / 'events.jsonl'
        if not path.exists():
            return True, None, 'ok'
        text = path.read_text(encoding='utf-8', errors='replace')
        prev = GENESIS
        for i, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                return False, i, f'empty line {i}'
            try:
                record = json.loads(line)
            except ValueError:
                return False, i, f'bad json at line {i}'
            if not isinstance(record, dict) or record.get('prev') != prev:
                return False, i, f'chain broken at line {i}'
            prev = _chain_hash(line)
        return True, None, 'ok'
    except Exception as exc:
        return False, None, f'error: {exc}'


def verify(jobdir) -> bool:
    """True when the log is absent, empty, or every line is valid JSON with an
    intact chain; False otherwise. Never raises on content problems."""
    ok, _line, _msg = verify_detail(jobdir)
    return ok


def read_events(jobdir):
    """Return list of event dicts in order. Raises ValueError on tamper/bad log."""
    path = Path(jobdir) / 'events.jsonl'
    if not path.exists():
        return []
    text = path.read_text(encoding='utf-8', errors='replace')
    prev = GENESIS
    events = []
    for idx, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise ValueError(f'events.jsonl line {idx}: empty line')
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise ValueError(f'events.jsonl line {idx}: invalid JSON') from exc
        if not isinstance(record, dict) or record.get('prev') != prev:
            raise ValueError(f'events.jsonl line {idx}: chain broken')
        events.append(record)
        prev = _chain_hash(line)
    return events


def count_events(jobdir, etype=None, wp=None):
    """Count matching events. Returns 0 on missing log; raises on tamper."""
    events = read_events(jobdir)
    n = 0
    for ev in events:
        if etype is not None and ev.get('type') != etype:
            continue
        if wp is not None and ev.get('wp') != wp:
            continue
        n += 1
    return n


def last_event(jobdir, etype=None, wp=None):
    """Last matching event dict or None. Raises on tamper."""
    events = read_events(jobdir)
    found = None
    for ev in events:
        if etype is not None and ev.get('type') != etype:
            continue
        if wp is not None and ev.get('wp') != wp:
            continue
        found = ev
    return found