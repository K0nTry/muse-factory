"""Usage guard tests: temp-home fixtures for --guard exit codes 3/4/0."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import usage_picture  # noqa: E402

_NOW = datetime.now(timezone.utc)
RESET = (_NOW + timedelta(days=1)).isoformat()
EPOCH = int((_NOW + timedelta(hours=1)).timestamp())


def _write_claude(home, five=10, seven=10, fetched_minutes_ago=0):
    path = Path(home) / ".claude.json"
    fetched_ms = int((_NOW - timedelta(minutes=fetched_minutes_ago)).timestamp() * 1000)
    path.write_text(json.dumps({
        "cachedUsageUtilization": {
            "fetchedAtMs": fetched_ms,
            "utilization": {
                "five_hour": {"utilization_precise": five, "resets_at": RESET},
                "seven_day": {"utilization_precise": seven, "resets_at": RESET},
            },
        },
    }), encoding="utf-8")


def _t3_checked_at(minutes_ago=0):
    return (_NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def _write_t3_claude(home, five=10, seven=10, checked_minutes_ago=0, reset=RESET):
    path = Path(home) / ".t3" / "caches" / "claudeAgent.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    checked = _t3_checked_at(checked_minutes_ago)
    path.write_text(json.dumps({
        "checkedAt": checked,
        "usageLimits": {"checkedAt": checked, "windows": [
            {"id": "five_hour", "label": "5 hour", "kind": "session",
             "windowDurationMins": 300, "usedPercent": five, "resetsAt": reset},
            {"id": "seven_day", "label": "7 day", "kind": "week",
             "windowDurationMins": 10080, "usedPercent": seven, "resetsAt": reset},
        ]},
    }), encoding="utf-8")


def _write_t3_codex(home, primary=10, secondary=10, checked_minutes_ago=0, reset=RESET):
    path = Path(home) / ".t3" / "caches" / "codex.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    checked = _t3_checked_at(checked_minutes_ago)
    path.write_text(json.dumps({
        "checkedAt": checked,
        "usageLimits": {"checkedAt": checked, "windows": [
            {"id": "primary", "label": "5 hour", "kind": "session",
             "windowDurationMins": 300, "usedPercent": primary, "resetsAt": reset},
            {"id": "secondary", "label": "7 day", "kind": "week",
             "windowDurationMins": 10080, "usedPercent": secondary, "resetsAt": reset},
        ]},
    }), encoding="utf-8")


def _write_codex(home, primary=10, secondary=10):
    path = Path(home) / ".codex" / "sessions" / "2026" / "01" / "01" / "rollout-test.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"payload": {"rate_limits": {
        "primary": {"used_percent": primary, "resets_at": EPOCH},
        "secondary": {"used_percent": secondary, "resets_at": EPOCH},
    }}}) + "\n", encoding="utf-8")


def _run(home):
    return usage_picture.main(["--guard"], home=home), home


def test_claude_week_93_blocks(tmp_path, capsys):
    _write_claude(tmp_path, seven=93)
    _write_codex(tmp_path)
    code, _ = _run(tmp_path)
    out = capsys.readouterr().out
    assert code == 3
    assert f"BLOCK claude seven_day 93% resets {RESET}" in out


def test_codex_primary_93_blocks(tmp_path, capsys):
    _write_claude(tmp_path)
    _write_codex(tmp_path, primary=93)
    code, _ = _run(tmp_path)
    out = capsys.readouterr().out
    assert code == 3
    assert "BLOCK codex primary_5h 93% resets" in out


def test_all_low_allows(tmp_path, capsys):
    _write_claude(tmp_path, five=10, seven=20)
    _write_codex(tmp_path, primary=30, secondary=40)
    code, _ = _run(tmp_path)
    out = capsys.readouterr().out
    assert code == 0
    assert "BLOCK" not in out and "UNKNOWN" not in out
    assert out.count("ALLOW ") == 4
    assert "ALLOW claude five_hour 10% resets" in out
    assert "ALLOW codex secondary_week 40% resets" in out


def test_missing_files_unknown_exit4(tmp_path, capsys):
    code, _ = _run(tmp_path)
    out = capsys.readouterr().out
    assert code == 4
    assert "UNKNOWN claude five_hour" in out
    assert "UNKNOWN claude seven_day" in out
    assert "UNKNOWN codex primary_5h" in out
    assert "UNKNOWN codex secondary_week" in out


def test_malformed_json_unknown_exit4(tmp_path, capsys):
    (tmp_path / ".claude.json").write_text("{not json", encoding="utf-8")
    codex = tmp_path / ".codex" / "sessions" / "rollout-bad.jsonl"
    codex.parent.mkdir(parents=True)
    codex.write_text("{bad json\n", encoding="utf-8")
    code, _ = _run(tmp_path)
    out = capsys.readouterr().out
    assert code == 4
    assert "UNKNOWN claude" in out
    assert "UNKNOWN codex" in out


def test_guard_provider_claude_unknown_codex_does_not_block(tmp_path, capsys):
    _write_claude(tmp_path)  # low usage; no codex source at all
    code = usage_picture.main(["--guard", "--provider", "claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0
    assert "ALLOW claude five_hour 10% resets" in out
    assert "ALLOW claude seven_day 10% resets" in out
    assert "codex" not in out
    code = usage_picture.main(["--guard", "--provider=claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0
    assert "codex" not in out


def test_guard_provider_claude_ignores_blocking_codex(tmp_path, capsys):
    _write_claude(tmp_path)
    _write_codex(tmp_path, primary=93, secondary=93)
    code = usage_picture.main(["--guard", "--provider", "claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0
    assert "codex" not in out and "BLOCK" not in out


def test_picture_one_line_per_model_ready_unknown(tmp_path, capsys):
    _write_claude(tmp_path)  # no codex source
    code = usage_picture.main([], home=tmp_path)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 0
    assert "claude: ready" in lines and "codex: UNKNOWN" in lines
    assert any(line.startswith("claude five_hour") and "FRESH" in line for line in lines)
    assert any(line.startswith("codex primary_5h") and "UNKNOWN" in line for line in lines)


def test_picture_cooling_until_latest_cooling_reset(tmp_path, capsys):
    soon = (_NOW + timedelta(hours=2)).isoformat()
    (tmp_path / ".claude.json").write_text(json.dumps({
        "cachedUsageUtilization": {"utilization": {
            "five_hour": {"utilization_precise": 95, "resets_at": soon},
            "seven_day": {"utilization_precise": 95, "resets_at": RESET},
        }},
    }), encoding="utf-8")
    _write_codex(tmp_path)
    code = usage_picture.main([], home=tmp_path)
    lines = capsys.readouterr().out.strip().splitlines()
    until = datetime.fromisoformat(RESET).strftime("%H:%M")
    assert code == 0
    assert f"claude: COOLING until {until}" in lines and "codex: ready" in lines


def test_picture_both_unknown_exit2(tmp_path, capsys):
    code = usage_picture.main([], home=tmp_path)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 2
    assert "claude: UNKNOWN" in lines and "codex: UNKNOWN" in lines


def test_t3_caches_fresh_picture_and_guard(tmp_path, capsys):
    _write_t3_claude(tmp_path, five=38, seven=22)
    _write_t3_codex(tmp_path, primary=8, secondary=28)
    code = usage_picture.main([], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0
    assert "claude five_hour used=38% remaining=62%" in out and "FRESH" in out
    assert "codex primary_5h used=8% remaining=92%" in out
    assert "claude: ready" in out and "codex: ready" in out
    code = usage_picture.main(["--guard"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0 and out.count("ALLOW ") == 4


def test_t3_stale_over_15min_is_unknown(tmp_path, capsys):
    _write_t3_claude(tmp_path, checked_minutes_ago=60)
    _write_t3_codex(tmp_path)
    code = usage_picture.main(["--guard"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 4
    assert "UNKNOWN claude five_hour" in out and "ALLOW claude" not in out
    assert "ALLOW codex primary_5h" in out
    code = usage_picture.main([], home=tmp_path)
    out = capsys.readouterr().out
    assert "claude five_hour" in out and "STALE" in out
    assert "claude: UNKNOWN" in out


def test_reset_passed_is_stale_unknown(tmp_path, capsys):
    past = (_NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    _write_t3_claude(tmp_path, reset=past)
    _write_t3_codex(tmp_path, reset=past)
    code = usage_picture.main(["--guard"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 4 and "UNKNOWN claude five_hour" in out and "ALLOW" not in out
    code = usage_picture.main([], home=tmp_path)
    out = capsys.readouterr().out
    assert "STALE" in out and "claude: UNKNOWN" in out


def test_claude_fallback_fetched_at_ms_fresh_and_stale(tmp_path, capsys):
    _write_claude(tmp_path, fetched_minutes_ago=0)
    code = usage_picture.main(["--guard", "--provider", "claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0 and "ALLOW claude five_hour 10% resets" in out
    _write_claude(tmp_path, fetched_minutes_ago=120)
    code = usage_picture.main(["--guard", "--provider", "claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 4 and "UNKNOWN claude five_hour" in out


def test_t3_claude_takes_precedence_over_fallback(tmp_path, capsys):
    _write_claude(tmp_path, five=99, seven=99, fetched_minutes_ago=120)
    _write_t3_claude(tmp_path, five=10, seven=10)
    code = usage_picture.main(["--guard", "--provider", "claude"], home=tmp_path)
    out = capsys.readouterr().out
    assert code == 0 and "ALLOW claude five_hour 10% resets" in out


def test_json_shape_values(tmp_path, capsys):
    _write_t3_claude(tmp_path, five=38, seven=22)
    _write_t3_codex(tmp_path, primary=8, secondary=28)
    code = usage_picture.main(["--json"], home=tmp_path)
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    claude = data["providers"]["claude"]
    assert claude["fresh"] is True and claude["as_of"] and claude["age_seconds"] >= 0
    five = claude["windows"]["five_hour"]
    assert five["used"] == 38 and five["remaining"] == 62
    assert five["reset"] == RESET and five["status"] == "FRESH"
    codex = data["providers"]["codex"]["windows"]["primary_5h"]
    assert codex["used"] == 8 and codex["remaining"] == 92 and codex["status"] == "FRESH"


def test_json_unknown_stays_unknown(tmp_path, capsys):
    code = usage_picture.main(["--json"], home=tmp_path)
    data = json.loads(capsys.readouterr().out)
    assert code == 2
    for prov in ("claude", "codex"):
        assert data["providers"][prov]["fresh"] is False
        for window in data["providers"][prov]["windows"].values():
            assert window["used"] is None and window["remaining"] is None
            assert window["status"] == "UNKNOWN"
