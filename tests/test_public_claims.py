"""Public result claims in README.md and docs/evidence.md need a proof pointer or "not proven yet"."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKERS = ("passed", "tests passing", "7/7")  # fixed literal list; case-insensitive
REGISTER = "## Public claims"
NOT_PROVEN = "not proven yet"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _split_register(text):
    """Return (text without the register section, register body or None)."""
    if REGISTER not in text:
        return text, None
    head, tail = text.split(REGISTER, 1)
    body, sep, rest = tail.partition("\n## ")
    return head + sep + rest, body


def _promises(text):
    out = []
    for line in text.splitlines():
        for cell in line.split("|"):
            cell = re.sub(r"^\s*[-*]\s+", "", cell).strip()
            if any(m in cell.lower() for m in MARKERS):
                out.append(cell)
    return out


def _proof_resolves(proof):
    path, _, heading = proof.partition("#")
    if not (ROOT / path).is_file():
        return False
    if not heading:
        return True
    return any(re.fullmatch(r"#+\s+" + re.escape(heading), ln.strip())
               for ln in _read(path).splitlines())


def test_public_claims_have_proof():
    evidence, register = _split_register(_read("docs/evidence.md"))
    promises = _promises(_read("README.md")) + _promises(evidence)
    assert promises, "marker scan found no promises"
    assert register is not None, f"no '{REGISTER}' in docs/evidence.md; uncovered promises:\n" + "\n".join(promises)
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")]
            for ln in register.splitlines() if ln.strip().startswith("|")]
    rows = [r for r in rows if len(r) == 3 and r[0] != "claim" and not set(r[0]) <= set("-: ")]
    claims = [r[0] for r in rows]
    bad = [r for r in rows if r[2] != NOT_PROVEN and not _proof_resolves(r[2])]
    assert not bad, f"proof is neither '{NOT_PROVEN}' nor an existing path or heading: {bad}"
    uncovered = [p for p in promises if not any(p in c for c in claims)]
    assert not uncovered, "promises not in the register:\n" + "\n".join(uncovered)
