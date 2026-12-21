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


def _write_claude(home, five=10, seven=10):
    path = Path(home) / ".claude.json"
    path.write_text(json.dumps({
        "cachedUsageUtilization": {"utilization": {
            "five_hour": {"utilization_precise": five, "resets_at": RESET},
            "seven_day": {"utilization_precise": seven, "resets_at": RESET},
        }},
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
    assert lines == ["claude: ready", "codex: UNKNOWN"]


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
    assert lines == [f"claude: COOLING until {until}", "codex: ready"]


def test_picture_both_unknown_exit2(tmp_path, capsys):
    code = usage_picture.main([], home=tmp_path)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 2
    assert lines == ["claude: UNKNOWN", "codex: UNKNOWN"]
