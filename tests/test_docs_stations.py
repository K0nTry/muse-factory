import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "stations.md"
CONFIG = ROOT / "adapter" / "config.example.yaml"
CHECKED_DOCS = [
    DOC,
    ROOT / "docs" / "muse.md",
    ROOT / "docs" / "access.md",
    ROOT / "docs" / "failure-map.md",
]


def _model_values():
    text = CONFIG.read_text(encoding="utf-8")
    values = set(re.findall(r"\bmodel:\s*([A-Za-z0-9._-]+)", text))
    for block in re.findall(r"\bfavorites:\s*\[([^\]]*)\]", text):
        values.update(value.strip() for value in block.split(",") if value.strip())
    return values


def test_config_forces_no_model():
    text = CONFIG.read_text(encoding="utf-8")
    assert "model:" not in text
    assert "favorites:" not in text


def test_thirteen_station_headings():
    text = DOC.read_text(encoding="utf-8")
    headings = re.findall(r"^## S(\d+) — ", text, re.MULTILINE)
    assert headings == [str(number) for number in range(1, 14)]
    assert "model: your choice" in text
    for label in ("Role:", "Input:", "Output:", "Fence:", "Evidence:"):
        assert text.count(label) == 13, label


def test_no_model_value_from_config():
    values = _model_values()
    assert not values, f"config.example.yaml forces model values: {sorted(values)}"
    for doc in CHECKED_DOCS:
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8").lower()
        for value in values:
            assert value.lower() not in text, f"{value} appears in {doc.name}"


def test_s6_gsd_mandatory_execution_only():
    text = DOC.read_text(encoding="utf-8")
    assert "mandatory execution-only" in text
    assert "cut/keep" not in text
