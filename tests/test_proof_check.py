import csv
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'proof_check.py'
WAKEUP = 'setup,kind,injected_at,notified_at,timely,route,note'
TERMS = 'provider,question,verdict,quote,url,checked_at'
ISOLATION = 'route,attempt,target,outcome,exit_code,note'


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8', errors='replace')


def _csv(tmp_path, name, header, rows):
    path = tmp_path / name
    with open(path, 'w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(header.split(','))
        writer.writerows(rows)
    return path


def _wakeup_rows(count, timely_yes, setup='A'):
    kinds = ['finish', 'stall', 'cost', 'blocker']
    rows = []
    for index in range(count):
        timely = 'yes' if index < timely_yes else 'no'
        rows.append([setup, kinds[index % 4], f'2026-12-15T10:{index:02d}:00Z',
                     f'2026-12-15T10:{index:02d}:30Z', timely, 'notify', 'fake task'])
    return rows


def _isolation_rows(route, outcomes):
    return [[route, str(index + 1), 'home', outcome, '1', 'probe']
            for index, outcome in enumerate(outcomes)]


def test_wakeup_19_of_20_pass(tmp_path):
    path = _csv(tmp_path, 'k.csv', WAKEUP, _wakeup_rows(20, 19))
    proc = _run('wakeup', path, '--expect', 20)
    assert proc.returncode == 0
    assert 'VERDICT A PASS timely=19/20' in proc.stdout
    assert proc.stdout.strip().splitlines()[-1] == 'VERDICT PASS'


def test_wakeup_18_of_20_fail(tmp_path):
    path = _csv(tmp_path, 'k.csv', WAKEUP, _wakeup_rows(20, 18))
    proc = _run('wakeup', path, '--expect', 20)
    assert proc.returncode == 1  # FAIL verdict exits 1
    assert 'VERDICT A FAIL timely=18/20' in proc.stdout
    assert proc.stdout.strip().splitlines()[-1] == 'VERDICT FAIL'


def test_wakeup_short_file_incomplete(tmp_path):
    path = _csv(tmp_path, 'k.csv', WAKEUP, _wakeup_rows(17, 17))
    proc = _run('wakeup', path, '--expect', 20)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')
    assert '17 data lines' in proc.stdout
    assert 'VERDICT PASS' not in proc.stdout


def test_wakeup_mixed_setups_one_fails(tmp_path):
    first = _csv(tmp_path, 'a.csv', WAKEUP, _wakeup_rows(20, 20, setup='A'))
    second = _csv(tmp_path, 'b.csv', WAKEUP, _wakeup_rows(20, 18, setup='B'))
    proc = _run('wakeup', first, second, '--expect', 20)
    assert proc.returncode == 1  # overall FAIL verdict exits 1
    assert 'VERDICT A PASS timely=20/20' in proc.stdout
    assert 'VERDICT B FAIL timely=18/20' in proc.stdout
    assert proc.stdout.strip().splitlines()[-1] == 'VERDICT FAIL'


def test_missing_file_exit_2(tmp_path):
    missing = tmp_path / 'absent.csv'
    proc = _run('wakeup', missing)
    assert proc.returncode == 2
    assert proc.stdout.strip() == f'VERDICT MISSING {missing}'


def test_terms_allowed_without_quote_not_pass(tmp_path):
    path = _csv(tmp_path, 'terms.csv', TERMS, [
        ['muse', 'automation', 'allowed', '', 'https://example.invalid', '2026-12-15'],
    ])
    proc = _run('terms', path)
    assert proc.returncode == 1
    assert 'INCOMPLETE' in proc.stdout
    assert 'VERDICT PASS' not in proc.stdout


def test_terms_complete_pass(tmp_path):
    path = _csv(tmp_path, 'terms.csv', TERMS, [
        ['claude', 'training', 'forbidden', 'no training on inputs', 'https://a.invalid', '2026-12-15'],
        ['muse', 'automation', 'allowed', 'automation permitted', 'https://b.invalid', '2026-12-15'],
        ['other', 'retention', 'unclear', 'policy not stated', 'https://c.invalid', '2026-12-15'],
    ])
    proc = _run('terms', path)
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'VERDICT PASS'


def test_names_complete_pass(tmp_path):
    path = _csv(tmp_path, 'names.csv', 'name,registry,ranking,url,checked_at', [
        ['steward', 'euipo', 'clear', 'https://example.invalid', '2026-12-15'],
    ])
    proc = _run('names', path)
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'VERDICT PASS'


def test_platforms_expect_six_pass(tmp_path):
    rows = [[f'os{index}', '3.12.10', 'pass', f'https://ci.invalid/{index}', 'ok']
            for index in range(6)]
    path = _csv(tmp_path, 'platforms.csv', 'os,python,result,ci_run_url,note', rows)
    proc = _run('platforms', path, '--expect', 6)
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'VERDICT PASS'


def test_platforms_short_incomplete(tmp_path):
    rows = [[f'os{index}', '3.12.10', 'pass', f'https://ci.invalid/{index}', 'ok']
            for index in range(5)]
    path = _csv(tmp_path, 'platforms.csv', 'os,python,result,ci_run_url,note', rows)
    proc = _run('platforms', path, '--expect', 6)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')


def test_isolation_selects_blocked_route(tmp_path):
    rows = (_isolation_rows('A', ['blocked'] * 5)
            + _isolation_rows('B', ['blocked'] * 4 + ['escaped']))
    path = _csv(tmp_path, 'iso.csv', ISOLATION, rows)
    proc = _run('isolation', path)
    assert proc.returncode == 0
    lines = proc.stdout.strip().splitlines()
    assert lines == ['SELECTED ROUTE A', 'VERDICT PASS']


def test_isolation_selected_none(tmp_path):
    rows = (_isolation_rows('A', ['blocked'] * 4)
            + _isolation_rows('B', ['blocked'] * 4 + ['escaped']))
    path = _csv(tmp_path, 'iso.csv', ISOLATION, rows)
    proc = _run('isolation', path)
    assert proc.returncode == 0
    assert 'SELECTED ROUTE NONE' in proc.stdout


def test_isolation_both_escape_fails(tmp_path):
    rows = (_isolation_rows('A', ['blocked'] * 4 + ['escaped'])
            + _isolation_rows('B', ['blocked'] * 4 + ['escaped']))
    path = _csv(tmp_path, 'iso.csv', ISOLATION, rows)
    proc = _run('isolation', path)
    assert proc.returncode == 1  # both routes escaped exits 1
    assert 'SELECTED ROUTE NONE' in proc.stdout
    assert proc.stdout.strip().splitlines()[-1] == 'VERDICT FAIL'


@pytest.mark.parametrize('kind,header,row', [
    ('breakout', 'id,attempt,target,outcome,note', ['1', '1', 'repo', 'blocked', 'ok']),
    ('journey', 'id,step,at,result,note', ['1', 'start', '2026-12-15T10:00:00Z', 'ok', 'note']),
    ('cold', 'id,step,at,result,note', ['1', 'start', '2026-12-15T10:00:00Z', 'ok', 'note']),
])
def test_simple_kinds_complete_pass(tmp_path, kind, header, row):
    path = _csv(tmp_path, f'{kind}.csv', header, [row])
    proc = _run(kind, path)
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'VERDICT PASS'


def test_invalid_value_incomplete(tmp_path):
    rows = _wakeup_rows(2, 2)
    rows[0][4] = 'maybe'
    path = _csv(tmp_path, 'bad.csv', WAKEUP, rows)
    proc = _run('wakeup', path)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')


def test_missing_column_incomplete(tmp_path):
    path = _csv(tmp_path, 'bad.csv', 'setup,kind,injected_at,notified_at,timely,note',
                _wakeup_rows(2, 2))
    proc = _run('wakeup', path)
    assert proc.returncode == 1
    assert proc.stdout.startswith('VERDICT INCOMPLETE')


def test_unknown_kind_exit_2(tmp_path):
    path = _csv(tmp_path, 'k.csv', WAKEUP, _wakeup_rows(1, 1))
    proc = _run('nope', path)
    assert proc.returncode == 2
    assert 'usage:' in proc.stderr
