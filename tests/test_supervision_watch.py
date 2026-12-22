import json
from contextlib import closing
import sqlite3
import subprocess
import sys
import tempfile
import time
from io import StringIO
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / 'scripts'))
import supervision_watch
from supervision_watch import classify, main

ROOT = Path(__file__).resolve().parent.parent
NOW = 1_797_345_200_000


def _row(**kw):
    base = {'id': 'ses_x', 'title': 'Title', 'time_created': NOW - 60_000,
            'time_updated': NOW - 1_000, 'time_idle': None, 'idle_outcome': None}
    base.update(kw)
    return base


def _tool(name, status, key='tool'):
    return {'type': 'tool', key: name, 'state': {'status': status}}


def test_classify_pending_question_running():
    parts = [_tool('question', 'running')]
    assert classify(_row(), parts, NOW, 300) == 'PENDING-QUESTION'


def test_classify_pending_precedence_over_failed_and_stall():
    old = _row(idle_outcome='failed', time_updated=NOW - 9_999_999)
    assert classify(old, [_tool('question', 'pending')], NOW, 300) == 'PENDING-QUESTION'
    # real db shape: tool name under "name", not "tool"
    assert classify(_row(), [_tool('question', 'running', key='name')], NOW, 300) == 'PENDING-QUESTION'


def test_classify_latest_tool_part_only():
    parts = [_tool('question', 'completed'), _tool('question', 'running')]
    assert classify(_row(), parts, NOW, 300) == 'RUNNING'


def test_classify_finish():
    assert classify(_row(idle_outcome='succeeded'), [_tool('read', 'completed')], NOW, 300) == 'FINISH'


def test_classify_failed():
    assert classify(_row(idle_outcome='failed'), [], NOW, 300) == 'FAILED'


def test_classify_interrupted():
    assert classify(_row(idle_outcome='interrupted'), [], NOW, 300) == 'INTERRUPTED'


def test_classify_stall():
    assert classify(_row(time_updated=NOW - 400_000), [], NOW, 300) == 'STALL'
    # boundary: age == stall_after is not yet a stall (rule is age > stall_after)
    assert classify(_row(time_updated=NOW - 300_000), [], NOW, 300) == 'RUNNING'


def test_classify_running():
    assert classify(_row(time_updated=NOW - 1_000), [_tool('read', 'running')], NOW, 300) == 'RUNNING'


def test_classify_idle_unknown():
    assert classify(_row(idle_outcome='something-else'), [], NOW, 300) == 'IDLE-UNKNOWN'
    assert classify(_row(time_updated=None), [], NOW, 300) == 'IDLE-UNKNOWN'


def _fixture_db(tmp_path):
    now = int(time.time() * 1000)
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.executescript(
        'CREATE TABLE session_v2(id TEXT, title TEXT, time_created INTEGER,'
        ' time_updated INTEGER, time_idle INTEGER, idle_outcome TEXT);'
        'CREATE TABLE session_part(session_id TEXT, type TEXT, ordinal INTEGER,'
        ' data TEXT, time_created INTEGER);')
    sessions = [
        ('ses_pending', 'Pending\nQuestion\tTitle', now - 900_000, now - 1_000, None, None),
        ('ses_done', 'Done title', now - 800_000, now - 2_000, now - 2_000, 'succeeded'),
        ('ses_fail', 'Failed title', now - 700_000, now - 3_000, now - 3_000, 'failed'),
        ('ses_stall', 'Stall title', now - 600_000, now - 400_000, None, None),
        ('ses_run', 'Running title', now - 500_000, now - 1_000, None, None),
    ]
    conn.executemany('INSERT INTO session_v2 VALUES (?,?,?,?,?,?)', sessions)
    parts = [
        ('ses_pending', 'tool', 0, json.dumps(
            {'type': 'tool', 'tool': 'question',
             'state': {'status': 'running', 'input': {'questions': ['SECRET-PART-TEXT']}}}), now - 1_000),
        ('ses_run', 'tool', 0, json.dumps(_tool('read', 'running')), now - 500),
    ]
    conn.executemany('INSERT INTO session_part VALUES (?,?,?,?,?)', parts)
    conn.commit()
    conn.close()
    return db


def test_cli_once_fixture_db(tmp_path):
    db = _fixture_db(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'supervision_watch.py'), '--db', str(db),
         '--once', '--limit', '20', '--stall-after-sec', '300'],
        capture_output=True, text=True, encoding='utf-8', errors='replace')
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 5
    states = {}
    for line in lines:
        _, state, sid, *title = line.split(' ')
        states[sid] = state
        assert ' '.join(title) == ' '.join(' '.join(title).split())  # single-line title
    assert states == {'ses_pending': 'PENDING-QUESTION', 'ses_done': 'FINISH', 'ses_fail': 'FAILED',
                      'ses_stall': 'STALL', 'ses_run': 'RUNNING'}
    assert 'Pending Question Title' in proc.stdout
    assert 'SECRET-PART-TEXT' not in proc.stdout  # part text/content never printed


def test_cli_session_filter(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    assert main(['--db', str(db), '--once', '--session', 'ses_done']) == 0
    out = capsys.readouterr().out
    assert out.strip() == 'EVENT FINISH ses_done Done title'


def test_cli_missing_db_exit2(tmp_path, capsys):
    assert main(['--db', str(tmp_path / 'nope.db'), '--once']) == 2
    assert 'not found' in capsys.readouterr().err


def test_cli_missing_tables_exit2(tmp_path, capsys):
    db = tmp_path / 'empty.db'
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE session_v2(id TEXT)')
    conn.commit()
    conn.close()
    assert main(['--db', str(db), '--once']) == 2
    assert 'missing table' in capsys.readouterr().err


_EXPECTED = {'ses_pending': 'PENDING-QUESTION', 'ses_done': 'FINISH', 'ses_fail': 'FAILED',
             'ses_stall': 'STALL', 'ses_run': 'RUNNING'}


def _run_once(db, state, capsys):
    assert main(['--db', str(db), '--once', '--limit', '20', '--stall-after-sec', '300',
                 '--state-file', str(state)]) == 0
    return capsys.readouterr()


def test_state_file_first_run_emits_and_writes(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'state.json'
    captured = _run_once(db, state, capsys)
    assert len(captured.out.strip().splitlines()) == 5
    assert captured.err == ''  # missing state file = empty, no warning
    assert json.loads(state.read_text(encoding='utf-8')) == _EXPECTED


def test_state_file_rerun_emits_nothing(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'state.json'
    _run_once(db, state, capsys)
    captured = _run_once(db, state, capsys)
    assert captured.out == ''
    assert 'EVENT' not in captured.out
    assert json.loads(state.read_text(encoding='utf-8')) == _EXPECTED


def test_state_file_transition_only(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'state.json'
    _run_once(db, state, capsys)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE session_v2 SET idle_outcome='succeeded' WHERE id='ses_run'")
    conn.commit()
    conn.close()
    captured = _run_once(db, state, capsys)
    assert captured.out.strip() == 'EVENT FINISH ses_run Running title'
    saved = json.loads(state.read_text(encoding='utf-8'))
    assert saved['ses_run'] == 'FINISH'
    assert {k: v for k, v in saved.items() if k != 'ses_run'} == {
        k: v for k, v in _EXPECTED.items() if k != 'ses_run'}


def test_state_file_corrupt_recovers(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'state.json'
    state.write_bytes(b'\x00\xff garbage {{{')
    captured = _run_once(db, state, capsys)
    assert 'warning' in captured.err
    assert len(captured.out.strip().splitlines()) == 5
    assert json.loads(state.read_text(encoding='utf-8')) == _EXPECTED


def test_state_file_missing_parent_exit2(tmp_path, capsys):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'nope' / 'state.json'
    assert main(['--db', str(db), '--once', '--state-file', str(state)]) == 2
    assert 'parent' in capsys.readouterr().err
    assert not state.exists()


def test_state_file_loop_dedupes_across_restarts(tmp_path, capsys, monkeypatch):
    db = _fixture_db(tmp_path)
    state = tmp_path / 'state.json'

    def _interrupt(_secs):
        raise KeyboardInterrupt

    monkeypatch.setattr(supervision_watch.time, 'sleep', _interrupt)
    argv = ['--db', str(db), '--limit', '20', '--stall-after-sec', '300',
            '--interval', '0', '--state-file', str(state)]
    assert main(argv) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 5
    assert json.loads(state.read_text(encoding='utf-8')) == _EXPECTED
    assert main(argv) == 0
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize(('event', 'expected'), [
    ({'pending_count': 1, 'status': 'failed', 'text': 'RATE_LIMIT'}, 'UNCLEAR'),
    ({'text': 'Provider usage limit reached'}, 'UNCLEAR'),
    ({'status': 'FAILED', 'text': 'rate_limit_exceeded'}, 'USAGE_HIT'),
    ({'text': 'BLOCKED waiting for approval'}, 'UNCLEAR'),
    ({'status': 'blocked'}, 'BLOCKED'),
    ({'status': 'completed'}, 'DONE'),
    ({'status': 'done', 'text': 'tests failed'}, 'UNCLEAR'),
    ({'status': 'done', 'text': 'rate limit observed'}, 'USAGE_HIT'),
    ({'status': 'completed', 'text': 'blocked earlier'}, 'UNCLEAR'),
    ({'status': 'completed', 'text': 'test error'}, 'UNCLEAR'),
    ({'status': 'interrupted', 'text': 'rate limit'}, 'ERROR'),
    ({'status': 'cancelled'}, 'ERROR'),
    ({'status': 'timeout'}, 'ERROR'),
    ({'status': 'stopped'}, 'ERROR'),
    ({'status': 'unexpected'}, 'UNCLEAR'),
    ({}, 'UNCLEAR'),
    ({'status': 'failed'}, 'ERROR'),
    ({'status': 'error'}, 'ERROR'),
    ({'text': 'ERROR: provider unavailable'}, 'UNCLEAR'),
    ({'status': 'running', 'text': 'Unblocked and processing'}, 'NONE'),
    ({'status': 'working'}, 'NONE'),
])
def test_thread_classification(event, expected, tmp_path, capsys):
    path = tmp_path / 'event.json'
    event['text'] = event.get('text', '') + ' PRIVATE-MESSAGE-CONTENT'
    path.write_text(json.dumps(event), encoding='utf-8')
    assert main(['--classify', str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == f'{expected}\n'
    assert captured.err == ''


def test_thread_classification_stdin(monkeypatch, capsys):
    monkeypatch.setattr(sys, 'stdin', StringIO('{"status":"COMPLETED"}'))
    assert main(['--classify', '-']) == 0
    assert capsys.readouterr().out == 'DONE\n'


@pytest.mark.parametrize('bad_input', ['PRIVATE-MESSAGE-CONTENT', '{"pending_count": true}'])
def test_thread_classification_invalid_json_is_private(bad_input, tmp_path, capsys):
    path = tmp_path / 'PRIVATE-PATH.json'
    path.write_text(bad_input, encoding='utf-8')
    assert main(['--classify', str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'ERROR cannot read thread event JSON\n'


def test_watch_repeated_read_failures_are_loud(tmp_path, capsys, monkeypatch):
    db = _fixture_db(tmp_path)
    calls = []

    def broken_snapshot(*args):
        calls.append(None)
        if len(calls) == 2:
            return []
        raise sqlite3.OperationalError('PRIVATE-READ-DETAIL')

    monkeypatch.setattr(supervision_watch, 'snapshot', broken_snapshot)
    assert main(['--db', str(db), '--interval', '0']) == 2
    assert len(calls) == 5  # the successful read resets the consecutive failure count
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'ERROR WATCH_READ_FAILED after 3 consecutive attempts\n'


def test_watch_read_failure_exits_nonzero(tmp_path):
    db = _fixture_db(tmp_path)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute('ALTER TABLE session_v2 DROP COLUMN title')
    result = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'supervision_watch.py'),
         '--db', str(db), '--interval', '0'],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr == 'ERROR WATCH_READ_FAILED after 3 consecutive attempts\n'


def test_watch_refuses_duplicate_thread_and_releases_lock(tmp_path, capsys, monkeypatch):
    db = _fixture_db(tmp_path)
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    for var in ('TMPDIR', 'TEMP', 'TMP'):
        monkeypatch.setenv(var, str(tmp_path))
    argv = ['--db', str(db), '--thread', 'duplicate-fixture', '--session', 'ses_run']

    def check_duplicate(_seconds):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / 'supervision_watch.py'), *argv],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 2
        assert result.stdout == ''
        assert result.stderr == 'ERROR WATCH_DUPLICATE\n'
        raise KeyboardInterrupt

    monkeypatch.setattr(supervision_watch.time, 'sleep', check_duplicate)
    assert main(argv) == 0
    assert capsys.readouterr().out == 'EVENT RUNNING\n'
    assert main(argv) == 0


@pytest.fixture
def lane_readback(tmp_path):
    ticket = tmp_path / 'ticket.md'
    evidence = tmp_path / 'observer.json'

    def command(*, ticket_harness='codex', ticket_model='gpt-6.2-sol', **overrides):
        ticket.write_text(f'Harness: {ticket_harness}\nModel: {ticket_model}\nEffort: medium\n',
                          encoding='utf-8')
        evidence.write_text(json.dumps({
            'threadId': 't3-fixture', 'providerInstanceId': 'provider-fixture', 'model': ticket_model,
            'driverKind': ticket_harness, 'reasoningEffort': 'medium', 'runtimeMode': 'full-access',
            **overrides,
        }), encoding='utf-8')
        return ['--readback', '--ticket', str(ticket), '--t3-evidence', str(evidence),
                '--thread', 't3-fixture']

    return command


def test_readback_mismatch_enforced(lane_readback):
    result = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'supervision_watch.py'),
         *lane_readback(reasoningEffort='high'), '--enforce'],
        capture_output=True, text=True, encoding='utf-8', timeout=10,
    )
    assert result.returncode == 1
    assert result.stdout == 'LANE_READBACK MISMATCH\nPAID_FREE paid\n'
    assert result.stderr == 'DEFECT LANE_MISMATCH fields=effort\n'


def test_readback_match(lane_readback, capsys):
    assert main(lane_readback() + ['--enforce']) == 0
    captured = capsys.readouterr()
    assert captured.out == 'LANE_READBACK MATCH\nPAID_FREE paid\n'
    assert captured.err == ''


@pytest.mark.parametrize(('key', 'field'), [
    ('providerInstanceId', 'provider'), ('model', 'model'), ('driverKind', 'harness'),
    ('reasoningEffort', 'effort'), ('runtimeMode', 'permission'),
])
def test_readback_unknown_enforced(lane_readback, capsys, key, field):
    args = lane_readback(**{key: 'UNKNOWN'})
    assert main(args + ['--enforce']) == 1
    captured = capsys.readouterr()
    assert 'LANE_READBACK UNKNOWN' in captured.out
    assert captured.err == f'DEFECT LANE_UNKNOWN fields={field}\n'


def test_readback_warns_before_enforcement(lane_readback, capsys):
    assert main(lane_readback(driverKind='wrong-harness')) == 0
    captured = capsys.readouterr()
    assert captured.out == 'LANE_READBACK MISMATCH\nPAID_FREE paid\n'
    assert captured.err == 'WARN LANE_MISMATCH fields=harness\n'


@pytest.mark.parametrize('suffix', ['-free', ':free'])
def test_readback_opencode_aliases_and_free_model(lane_readback, capsys, suffix):
    args = lane_readback(ticket_harness='opencode', ticket_model=f'opencode/synthetic{suffix}',
                         driverKind=None, reasoningEffort=None, runtimeMode=None,
                         harness='opencode', variant='medium', permission='auto', paid_free='paid')
    assert main(args + ['--enforce']) == 0
    assert capsys.readouterr().out == 'LANE_READBACK MATCH\nPAID_FREE free\n'


def test_readback_rejects_another_threads_evidence(lane_readback, capsys):
    assert main(lane_readback(threadId='different-thread') + ['--enforce']) == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'observer evidence thread does not match --thread' in captured.err


def _append_ticket_lines(args, *lines):
    ticket = Path(args[args.index('--ticket') + 1])
    ticket.write_text(ticket.read_text(encoding='utf-8') + ''.join(f'{line}\n' for line in lines),
                      encoding='utf-8')
    return args


@pytest.mark.parametrize('key', ['role', 'lane'])
def test_readback_role_match(lane_readback, capsys, key):
    args = _append_ticket_lines(lane_readback(**{key: 'builder'}), 'Lane: builder')
    assert main(args + ['--enforce']) == 0
    assert capsys.readouterr().out == 'LANE_READBACK MATCH\nPAID_FREE paid\n'


def test_readback_role_mismatch(lane_readback, capsys):
    args = _append_ticket_lines(lane_readback(role='reviewer'), 'Lane: builder')
    assert main(args + ['--enforce']) == 1
    captured = capsys.readouterr()
    assert captured.out == 'LANE_READBACK MISMATCH\nPAID_FREE paid\n'
    assert captured.err == 'DEFECT LANE_MISMATCH fields=role\n'


def test_readback_permission_mismatch(lane_readback, capsys):
    args = _append_ticket_lines(lane_readback(runtimeMode='read-only'), 'Permission: full-access')
    assert main(args + ['--enforce']) == 1
    captured = capsys.readouterr()
    assert captured.out == 'LANE_READBACK MISMATCH\nPAID_FREE paid\n'
    assert captured.err == 'DEFECT LANE_MISMATCH fields=permission\n'


def test_readback_declared_lane_missing_role_unknown(lane_readback, capsys):
    args = _append_ticket_lines(lane_readback(), 'Lane: builder')
    assert main(args + ['--enforce']) == 1
    captured = capsys.readouterr()
    assert 'LANE_READBACK UNKNOWN' in captured.out
    assert captured.err == 'DEFECT LANE_UNKNOWN fields=role\n'


# --- WP-03: --skills GSD load proof from the session db -------------------

def _skills_db(tmp_path, parts):
    """Fixture db with one session and the given (session, type, ordinal,
    data, time_created) part rows; returns the db path."""
    db = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db)
    conn.executescript(
        'CREATE TABLE session_v2(id TEXT, title TEXT, time_created INTEGER,'
        ' time_updated INTEGER, time_idle INTEGER, idle_outcome TEXT);'
        'CREATE TABLE session_part(session_id TEXT, type TEXT, ordinal INTEGER,'
        ' data TEXT, time_created INTEGER);')
    conn.execute("INSERT INTO session_v2 VALUES ('ses_gsd', 'GSD lane', 1, 2, NULL, NULL)")
    conn.executemany('INSERT INTO session_part VALUES (?,?,?,?,?)', parts)
    conn.commit()
    conn.close()
    return db


def _read_part(name, path, status='completed', ordinal=0):
    state = {'status': status, 'input': {'path': path}}
    return ('ses_gsd', 'tool', ordinal,
            json.dumps({'type': 'tool', 'name': name, 'state': state}), ordinal)


def test_skills_proven_from_session_read(tmp_path, capsys):
    skill_path = str(tmp_path / 'work' / '.opencode' / 'skills' / 'gsd-fast' / 'SKILL.md')
    db = _skills_db(tmp_path, [_read_part('read', skill_path)])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 0
    captured = capsys.readouterr()
    assert captured.out == f'GSD PROVEN skill=gsd-fast path={skill_path}\n'
    assert captured.err == ''


def test_skills_proven_cli_exit_zero(tmp_path):
    skill_path = str(tmp_path / 'work' / '.opencode' / 'skills' / 'gsd-fast' / 'SKILL.md')
    db = _skills_db(tmp_path, [_read_part('read', skill_path)])
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'supervision_watch.py'),
         '--db', str(db), '--skills', 'ses_gsd'],
        capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == f'GSD PROVEN skill=gsd-fast path={skill_path}'


def test_skills_forward_slash_path_proven(tmp_path, capsys):
    skill_path = str(tmp_path).replace('\\', '/') + '/work/.opencode/skills/gsd-fast/SKILL.md'
    db = _skills_db(tmp_path, [_read_part('read', skill_path)])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 0
    assert capsys.readouterr().out.strip() == f'GSD PROVEN skill=gsd-fast path={skill_path}'


def test_skills_missing_session_exit1(tmp_path, capsys):
    db = _skills_db(tmp_path, [_read_part('read', str(tmp_path / 'ticket.md'))])
    assert main(['--db', str(db), '--skills', 'ses_unknown']) == 1
    captured = capsys.readouterr()
    assert captured.out == 'GSD MISSING session=ses_unknown\n'
    assert captured.err == ''


def test_skills_declaration_text_is_not_evidence(tmp_path, capsys):
    skill_path = str(tmp_path / 'work' / '.opencode' / 'skills' / 'gsd-fast' / 'SKILL.md')
    text = json.dumps({'type': 'text',
                       'text': f'Skills: unlazy=loaded gsd=core:gsd-fast {skill_path}'})
    db = _skills_db(tmp_path, [('ses_gsd', 'text', 0, text, 0)])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 1
    assert capsys.readouterr().out == 'GSD MISSING session=ses_gsd\n'


def test_skills_non_gsd_read_is_not_evidence(tmp_path, capsys):
    db = _skills_db(tmp_path, [_read_part('read', str(tmp_path / 'tickets' / 'WP-03.md'))])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 1
    assert capsys.readouterr().out == 'GSD MISSING session=ses_gsd\n'


def test_skills_failed_read_is_not_evidence(tmp_path, capsys):
    skill_path = str(tmp_path / 'work' / '.opencode' / 'skills' / 'gsd-fast' / 'SKILL.md')
    db = _skills_db(tmp_path, [_read_part('read', skill_path, status='error')])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 1
    assert capsys.readouterr().out == 'GSD MISSING session=ses_gsd\n'


def test_skills_edit_content_is_not_evidence(tmp_path, capsys):
    # A GSD path inside edit/write content is a mention, never a load read.
    skill_path = str(tmp_path / 'work' / '.opencode' / 'skills' / 'gsd-fast' / 'SKILL.md')
    part = ('ses_gsd', 'tool', 0, json.dumps({
        'type': 'tool', 'name': 'edit',
        'state': {'status': 'completed',
                  'input': {'filePath': str(tmp_path / 'notes.md'),
                            'content': f'GSD PROVEN skill=gsd-fast path={skill_path}\n'}}}), 0)
    db = _skills_db(tmp_path, [part])
    assert main(['--db', str(db), '--skills', 'ses_gsd']) == 1
    assert capsys.readouterr().out == 'GSD MISSING session=ses_gsd\n'


def test_skills_missing_db_exit2(tmp_path):
    assert main(['--db', str(tmp_path / 'nope.db'), '--skills', 'ses_gsd']) == 2


def test_skills_empty_session_is_arg_error():
    with pytest.raises(SystemExit) as excinfo:
        main(['--skills', ''])
    assert excinfo.value.code == 2


def test_recovery_bound_is_24_minutes_not_24_hours():
    assert supervision_watch.RECOVERY_BOUND_SEC == 24 * 60
    events = [
        {'type': 'dispatched', 'wp': 'WP-01', 'ts': '2026-01-01T00:00:00Z',
         'model': 'opencode/some-free', 'lane': 'builder'},
        {'type': 'quiet', 'wp': 'WP-01', 'ts': '2026-01-01T00:01:00Z'},
        {'type': 'restart', 'wp': 'WP-01', 'ts': '2026-01-01T00:02:00Z'},
        {'type': 'quiet', 'wp': 'WP-01', 'ts': '2026-01-01T00:03:00Z'},
    ]
    # 25 minutes after first quiet exceeds the 24-minute bound
    from datetime import datetime, timezone
    now_ts = datetime(2026, 1, 1, 0, 26, tzinfo=timezone.utc).timestamp()
    plan = supervision_watch.recovery_plan(events, 'WP-01', now_ts=now_ts)
    assert plan['bound_sec'] == 24 * 60
    assert plan['exceeded_bound'] is True
