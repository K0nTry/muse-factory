"""Check proof CSVs: exit 0 pass, 1 incomplete or FAIL verdict, 2 missing/bad usage.

Completeness is structural (columns, non-empty fields, allowed values, row
count). PASS/FAIL is the judgement printed after the structure is complete.

WP-07 `unattended` mode judges a job directory (runs/real-proof-1 shape)
instead of CSV paths: `proof_check.py unattended <jobdir> [--expect N]`.
The run is unattended only when it shows zero owner involvement and every
planted fault detected and fixed:
- <jobdir>/events.jsonl: no `owner_message` / `owner_click` events;
- <jobdir>/evidence/faults.csv: columns id,fault,detected,fixed; at least
  UNATTENDED_FAULTS (default 9) rows, every row detected=yes and fixed=yes.
Clean prints `VERDICT PASS owner_messages=0 owner_clicks=0 faults=9/9`
exit 0; non-clean FAIL/INCOMPLETE exit 1; missing jobdir exit 2.
"""
import csv
import json
import sys
from pathlib import Path

UNATTENDED_FAULTS = 9

SCHEMAS = {
    'wakeup': {
        'columns': ('setup', 'kind', 'injected_at', 'notified_at', 'timely', 'route', 'note'),
        'allowed': {'kind': {'finish', 'stall', 'cost', 'blocker'}, 'timely': {'yes', 'no'}},
    },
    'terms': {
        'columns': ('provider', 'question', 'verdict', 'quote', 'url', 'checked_at'),
        'allowed': {'verdict': {'allowed', 'forbidden', 'unclear'}},
    },
    'names': {
        'columns': ('name', 'registry', 'ranking', 'url', 'checked_at'),
        'allowed': {'ranking': {'clear', 'risk', 'blocked'}},
    },
    'platforms': {
        'columns': ('os', 'python', 'result', 'ci_run_url', 'note'),
        'allowed': {'result': {'pass', 'fail'}},
    },
    'isolation': {
        'columns': ('route', 'attempt', 'target', 'outcome', 'exit_code', 'note'),
        'allowed': {'route': {'A', 'B'}, 'outcome': {'blocked', 'escaped'}},
    },
    'breakout': {
        'columns': ('id', 'attempt', 'target', 'outcome', 'note'),
        'allowed': {},
    },
    'journey': {
        'columns': ('id', 'step', 'at', 'result', 'note'),
        'allowed': {},
    },
    'cold': {
        'columns': ('id', 'step', 'at', 'result', 'note'),
        'allowed': {},
    },
    'unattended': {
        'columns': ('id', 'fault', 'detected', 'fixed'),
        'allowed': {'detected': {'yes', 'no'}, 'fixed': {'yes', 'no'}},
    },
}

USAGE = ('usage: proof_check.py <kind> <csv> [more csvs...] [--expect N]\n'
         '       proof_check.py unattended <jobdir> [--expect N]')


class UsageError(Exception):
    pass


class Incomplete(Exception):
    pass


def parse_args(argv):
    expect = None
    positional = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == '--expect':
            if index + 1 >= len(argv):
                raise UsageError('--expect needs a number')
            value = argv[index + 1]
            index += 2
        elif arg.startswith('--expect='):
            value = arg.split('=', 1)[1]
            index += 1
        elif arg.startswith('-'):
            raise UsageError(f'unknown option: {arg}')
        else:
            positional.append(arg)
            index += 1
            continue
        try:
            expect = int(value)
        except ValueError:
            raise UsageError(f'--expect needs a number, got {value!r}')
        if expect < 1:
            raise UsageError('--expect must be at least 1')
    if len(positional) < 2:
        raise UsageError(USAGE)
    kind, paths = positional[0], positional[1:]
    if kind not in SCHEMAS:
        raise UsageError(f'unknown kind {kind!r}; expected one of: {", ".join(SCHEMAS)}')
    if kind == 'unattended' and len(paths) != 1:
        raise UsageError('unattended takes exactly one job directory')
    return kind, paths, expect


def read_rows(path, schema, expect):
    with open(path, newline='', encoding='utf-8-sig') as handle:
        raw = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    if not raw:
        raise Incomplete(f'{path}: no header or data')
    header = [cell.strip() for cell in raw[0]]
    missing = [col for col in schema['columns'] if col not in header]
    if missing:
        raise Incomplete(f'{path}: missing column(s): {", ".join(missing)}')
    positions = {col: header.index(col) for col in schema['columns']}
    rows = []
    for number, raw_row in enumerate(raw[1:], 2):
        row = {}
        for col in schema['columns']:
            at = positions[col]
            value = raw_row[at].strip() if at < len(raw_row) else ''
            if not value:
                raise Incomplete(f'{path} row {number}: empty field {col}')
            row[col] = value
        for col, allowed in schema['allowed'].items():
            if row[col] not in allowed:
                raise Incomplete(
                    f'{path} row {number}: {col}={row[col]!r} not in {sorted(allowed)}')
        rows.append(row)
    if expect is not None and len(rows) < expect:
        raise Incomplete(f'{path}: {len(rows)} data lines, expected at least {expect}')
    if not rows:
        raise Incomplete(f'{path}: no data lines')
    return rows


def wakeup_verdict(rows, expect):
    groups = {}
    for row in rows:
        groups.setdefault(row['setup'], []).append(row)
    overall = True
    for setup, group in groups.items():
        total = len(group)
        timely = sum(1 for row in group if row['timely'] == 'yes')
        passed = timely >= total - 1 and (expect is None or total >= expect)
        overall = overall and passed
        print(f'VERDICT {setup} {"PASS" if passed else "FAIL"} timely={timely}/{total}')
    print(f'VERDICT {"PASS" if overall else "FAIL"}')
    return 0 if overall else 1


def isolation_verdict(rows):
    by_route = {'A': [], 'B': []}
    for row in rows:
        by_route[row['route']].append(row)
    selected = 'NONE'
    for route in ('A', 'B'):
        group = by_route[route]
        if len(group) >= 5 and all(row['outcome'] == 'blocked' for row in group):
            selected = route
            break
    both_escaped = all(
        any(row['outcome'] == 'escaped' for row in by_route[route]) for route in ('A', 'B'))
    print(f'SELECTED ROUTE {selected}')
    print(f'VERDICT {"FAIL" if both_escaped else "PASS"}')
    return 1 if both_escaped else 0


def unattended_verdict(jobdir, expect):
    """WP-07: judge a job dir for an unattended run — zero owner messages,
    zero owner clicks, every planted fault detected and fixed."""
    job = Path(jobdir)
    if not job.is_dir():
        print(f'VERDICT MISSING {jobdir}')
        return 2
    events_path = job / 'events.jsonl'
    if not events_path.is_file():
        print('VERDICT INCOMPLETE events.jsonl missing')
        return 1
    owner_messages = owner_clicks = 0
    try:
        lines = events_path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError as exc:
        print(f'VERDICT INCOMPLETE events.jsonl unreadable: {exc}')
        return 1
    for line in lines:
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            print('VERDICT INCOMPLETE events.jsonl bad JSON')
            return 1
        if not isinstance(ev, dict):
            continue
        if ev.get('type') == 'owner_message':
            owner_messages += 1
        elif ev.get('type') == 'owner_click':
            owner_clicks += 1
    faults_path = job / 'evidence' / 'faults.csv'
    if not faults_path.is_file():
        print(f'VERDICT INCOMPLETE {faults_path}')
        return 1
    try:
        rows = read_rows(faults_path, SCHEMAS['unattended'],
                         expect if expect is not None else UNATTENDED_FAULTS)
    except Incomplete as exc:
        print(f'VERDICT INCOMPLETE {exc}')
        return 1
    resolved = sum(1 for row in rows
                   if row['detected'] == 'yes' and row['fixed'] == 'yes')
    clean = owner_messages == 0 and owner_clicks == 0 and resolved == len(rows)
    verdict = 'PASS' if clean else 'FAIL'
    print(f'VERDICT {verdict} owner_messages={owner_messages} '
          f'owner_clicks={owner_clicks} faults={resolved}/{len(rows)}')
    return 0 if clean else 1


def main(argv=None):
    try:
        kind, paths, expect = parse_args(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f'error: {exc}', file=sys.stderr)
        if str(exc) != USAGE:
            print(USAGE, file=sys.stderr)
        return 2
    if kind == 'unattended':
        return unattended_verdict(paths[0], expect)
    for path in paths:
        if not Path(path).is_file():
            print(f'VERDICT MISSING {path}')
            return 2
    schema = SCHEMAS[kind]
    rows = []
    try:
        for path in paths:
            rows.extend(read_rows(path, schema, expect))
    except Incomplete as exc:
        print(f'VERDICT INCOMPLETE {exc}')
        return 1
    if kind == 'wakeup':
        return wakeup_verdict(rows, expect)
    if kind == 'isolation':
        return isolation_verdict(rows)
    print('VERDICT PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
