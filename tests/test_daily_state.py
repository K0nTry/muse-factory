import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))
import daily_state
from daily_state import main

STATE = """# STATE
Job: demo
Updated: 2026-12-15T10:00:00
Phase: build WP-02
Attempts: WP-02: 1 of 2
Next: run tests
Result: partial progress
Stop reason: none
"""


def _job(tmp_path, state=STATE):
    job = tmp_path / 'job'
    job.mkdir()
    (job / 'STATE.md').write_text(state, encoding='utf-8')
    return job


def _run(job, db, *extra):
    return main(['settle', str(job), '--db', str(db), '--date', '2026-12-15', *extra])


def test_settle_creates_daily_file_unknown_thread(tmp_path, capsys):
    job = _job(tmp_path)
    rc = _run(job, tmp_path / 'missing.db')
    out = capsys.readouterr().out
    assert rc == 0
    daily = job / 'daily' / '2026-12-15.md'
    text = daily.read_text(encoding='utf-8')
    assert text.startswith('# Daily 2026-12-15\n')
    assert '## Settle ' in text
    assert 'Updated: 2026-12-15T10:00:00\n' in text
    assert 'Phase: build WP-02\n' in text
    assert 'Attempts: WP-02: 1 of 2\n' in text
    assert 'Previous thread: UNKNOWN\n' in text
    assert 'Next: run tests\n' in text
    assert 'Result: partial progress\n' in text
    assert 'Stop reason: none\n' in text
    line = out.strip()
    assert line.startswith('HANDOFF previous-thread=UNKNOWN phase=build WP-02 next=run tests file=')
    assert line.endswith(str(daily))


def test_missing_keys_become_unknown(tmp_path, capsys):
    job = _job(tmp_path, '# STATE\nPhase: setup\n')
    rc = _run(job, tmp_path / 'missing.db')
    text = (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert rc == 0
    for key in ('Updated', 'Attempts', 'Next', 'Result', 'Stop reason'):
        assert f'{key}: UNKNOWN\n' in text
    assert 'Phase: setup\n' in text


def test_db_previous_thread_latest_matching_normalised(tmp_path, capsys):
    job = _job(tmp_path)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE session_v2(id TEXT, directory TEXT, time_updated INTEGER)')
    conn.executemany(
        'INSERT INTO session_v2 VALUES (?, ?, ?)',
        [
            ('ses_other', str(tmp_path / 'other'), 999),
            ('ses_old', str(job), 100),
            ('ses_new', str(job).replace('\\', '/') + '/', 200),
        ],
    )
    conn.commit()
    conn.close()
    rc = _run(job, db)
    assert rc == 0
    text = (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert 'Previous thread: ses_new\n' in text
    assert 'HANDOFF previous-thread=ses_new phase=build WP-02 next=run tests file=' in capsys.readouterr().out


def test_db_previous_thread_matches_non_canonical_stored_path(tmp_path, capsys):
    # Stored directory has a redundant ./ segment; a plain string compare misses it
    # while a resolved compare (both sides) matches. This is the Windows-local failure.
    job = _job(tmp_path)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE session_v2(id TEXT, directory TEXT, time_updated INTEGER)')
    conn.execute('INSERT INTO session_v2 VALUES (?, ?, ?)', ('ses_dot', str(job) + '/./', 1))
    conn.commit()
    conn.close()
    rc = _run(job, db)
    assert rc == 0
    text = (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert 'Previous thread: ses_dot\n' in text


def test_db_no_match_and_unreadable_db_unknown(tmp_path, capsys):
    job = _job(tmp_path)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE session_v2(id TEXT, directory TEXT, time_updated INTEGER)')
    conn.execute('INSERT INTO session_v2 VALUES (?, ?, ?)', ('ses_x', str(tmp_path / 'elsewhere'), 1))
    conn.commit()
    conn.close()
    assert _run(job, db) == 0
    assert 'Previous thread: UNKNOWN\n' in (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    capsys.readouterr()
    bad = tmp_path / 'bad.db'
    bad.write_text('not sqlite', encoding='utf-8')
    assert _run(job, bad) == 0
    assert 'Previous thread: UNKNOWN\n' in (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    capsys.readouterr()


def test_previous_thread_overrides_db(tmp_path, capsys):
    job = _job(tmp_path)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE session_v2(id TEXT, directory TEXT, time_updated INTEGER)')
    conn.execute('INSERT INTO session_v2 VALUES (?, ?, ?)', ('ses_db', str(job), 10))
    conn.commit()
    conn.close()
    rc = _run(job, db, '--previous-thread', 'ses_cli')
    out = capsys.readouterr().out
    assert rc == 0
    assert 'Previous thread: ses_cli\n' in (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert 'HANDOFF previous-thread=ses_cli phase=build WP-02 next=run tests file=' in out


def test_rerun_same_date_replaces_settle_block(tmp_path, capsys):
    job = _job(tmp_path)
    assert _run(job, tmp_path / 'missing.db') == 0
    first = (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert 'Next: run tests\n' in first
    capsys.readouterr()
    (job / 'STATE.md').write_text(STATE.replace('Next: run tests', 'Next: ship it'), encoding='utf-8')
    assert _run(job, tmp_path / 'missing.db') == 0
    second = (job / 'daily' / '2026-12-15.md').read_text(encoding='utf-8')
    assert second.count('## Settle') == 1
    assert second.count('# Daily 2026-12-15') == 1
    assert 'Next: ship it\n' in second
    assert 'Next: run tests' not in second


def test_missing_state_exits_2(tmp_path, capsys):
    job = tmp_path / 'emptyjob'
    job.mkdir()
    rc = main(['settle', str(job), '--db', str(tmp_path / 'missing.db')])
    err = capsys.readouterr().err
    assert rc == 2
    assert 'STATE.md missing' in err
    assert not (job / 'daily').exists()


def test_default_date_is_today_local(tmp_path, capsys):
    import datetime
    job = _job(tmp_path)
    rc = main(['settle', str(job), '--db', str(tmp_path / 'missing.db')])
    assert rc == 0
    today = datetime.date.today().isoformat()
    assert (job / 'daily' / f'{today}.md').is_file()
