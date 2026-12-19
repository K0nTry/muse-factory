import re
from pathlib import Path

CI_YML = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def _matrix_list(text, key):
    match = re.search(rf"^\s+{key}:\s*\[(.+)\]\s*$", text, re.MULTILINE)
    assert match, f"matrix {key} list not found"
    return [value.strip().strip("\"'") for value in match.group(1).split(",")]


def _continue_on_error(expr, os_name, python):
    inner = expr.removeprefix("${{").removesuffix("}}").strip()
    inner = inner.replace("matrix.os", repr(os_name)).replace("matrix.python", repr(python))
    inner = inner.replace("||", " or ").replace("&&", " and ")
    inner = re.sub(r"!(?!=)", " not ", inner)
    return eval(inner)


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
    assert oses == ["windows-latest", "ubuntu-24.04", "macos-latest"]
    assert pythons == ["3.9", "3.12.10"]
    excludes = _matrix_excludes(text)
    # macos-latest + 3.9 has no supported runner; excluded, not dropped silently.
    assert excludes == [("macos-latest", "3.9")]
    combos = [(o, p) for o in oses for p in pythons if (o, p) not in excludes]
    assert len(combos) == 5
    assert ("windows-latest", "3.12.10") in combos
    assert ("macos-latest", "3.12.10") in combos
    assert "runs-on: ${{ matrix.os }}" in text
    assert "python-version: ${{ matrix.python }}" in text


def test_ci_continue_on_error_only_non_required():
    text = CI_YML.read_text(encoding="utf-8")
    oses = _matrix_list(text, "os")
    pythons = _matrix_list(text, "python")
    excludes = _matrix_excludes(text)
    match = re.search(r"^\s+continue-on-error:\s*(.+)$", text, re.MULTILINE)
    assert match, "continue-on-error missing"
    expr = match.group(1).strip()
    assert expr.startswith("${{") and expr.endswith("}}")
    for os_name in oses:
        for python in pythons:
            if (os_name, python) in excludes:
                continue
            required = (os_name, python) == ("windows-latest", "3.12.10")
            assert _continue_on_error(expr, os_name, python) is (not required), (os_name, python)
