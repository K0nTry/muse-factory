"""Check proof CSVs: exit 0 pass, 1 incomplete or FAIL verdict, 2 missing/bad usage.

Completeness is structural (columns, non-empty fields, allowed values, row
count). PASS/FAIL is the judgement printed after the structure is complete.
"""
import csv
import sys
from pathlib import Path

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
}

USAGE = 'usage: proof_check.py <kind> <csv> [more csvs...] [--expect N]'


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


def main(argv=None):
    try:
        kind, paths, expect = parse_args(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f'error: {exc}', file=sys.stderr)
        if str(exc) != USAGE:
            print(USAGE, file=sys.stderr)
        return 2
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
