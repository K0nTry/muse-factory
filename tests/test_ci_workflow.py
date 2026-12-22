import re
from pathlib import Path

CI_YML = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def _matrix_list(text, key):
    match = re.search(rf"^\s+{key}:\s*\[(.+)\]\s*$", text, re.MULTILINE)
    assert match, f"matrix {key} list not found"
    return [value.strip().strip("\"'") for value in match.group(1).split(",")]


def test_ci_workflow():
    text = CI_YML.read_text(encoding="utf-8")
    assert "push" in text
    assert "pull_request" in text
    assert "main" in text
    assert "3.12.10" in text
    assert "python -m pip install -r requirements-dev.txt" in text
    assert "secret_scan.py" in text
    version_line = re.search(r"python-version:\s*(.+)", text).group(1).strip()
    assert "latest" not in version_line


def _matrix_excludes(text):
    return re.findall(
        r"^\s+-\s*os:\s*['\"]?([\w.-]+)['\"]?\s*\n\s+python:\s*['\"]?([\d.]+)['\"]?\s*$",
        text,
        re.MULTILINE,
    )


def test_ci_matrix_supported_combos():
    text = CI_YML.read_text(encoding="utf-8")
    oses = _matrix_list(text, "os")
    pythons = _matrix_list(text, "python")
    assert oses == ["windows-latest", "ubuntu-24.04"]
    assert pythons == ["3.9", "3.12.10"]
    excludes = _matrix_excludes(text)
    assert excludes == []
    combos = [(o, p) for o in oses for p in pythons if (o, p) not in excludes]
    assert len(combos) == 4
    assert ("windows-latest", "3.12.10") in combos
    assert ("ubuntu-24.04", "3.12.10") in combos
    assert "runs-on: ${{ matrix.os }}" in text
    assert "python-version: ${{ matrix.python }}" in text


def test_ci_all_matrix_jobs_required():
    text = CI_YML.read_text(encoding="utf-8")
    assert "continue-on-error" not in text
