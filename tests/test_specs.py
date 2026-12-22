"""Guards for specs/iamjson-canonical-form.md and its reference fixture.

The fixture is the authority for the spec's example hash: the spec text
points at it instead of hardcoding a digest, so this test is what keeps the
document, the canonical string, and the SHA-256 from drifting apart.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "specs" / "iamjson-canonical-form.md"
FIXTURE = ROOT / "specs" / "fixtures" / "iamjson-canonical-form.reference.json"


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _number(value) -> str:
    """The subset of RFC 8785 number formatting the fixture exercises.

    Not a full JCS implementation -- just enough to prove the spec's
    numeric-equivalence rule (1 == 1.0, 1e2 == 100, -0.0 -> 0).
    """
    if isinstance(value, int):
        return str(value)
    if value == 0:
        return "0"  # covers -0.0
    if float(value).is_integer() and abs(value) < 1e21:
        return str(int(value))
    return repr(value)


def _load():
    return json.loads(FIXTURE.read_text())


def test_spec_header_points_at_the_real_file():
    text = SPEC.read_text()
    assert "specs/iamjson-canonical-form.md" in text
    assert "iam-json-canonical-form.md" not in text


def test_spec_does_not_hardcode_a_placeholder_hash():
    assert "e3b0" not in SPEC.read_text()


def test_reference_vector_canonical_and_hash():
    vector = _load()["vector"]
    canonical = _canonical(vector["input"])
    assert canonical == vector["canonical"]
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == vector["sha256"]


def test_numeric_equivalence_pairs():
    pairs = _load()["numeric_equivalence"]["pairs"]
    assert pairs
    for pair in pairs:
        rendered = {_number(v) for v in pair["values"]}
        assert rendered == {pair["canonical"]}, pair


def test_unicode_serialization_is_not_ascii_escaped():
    case = _load()["unicode_serialization"]
    canonical = _canonical(case["input"])
    assert canonical == case["canonical"]
    assert "é" in canonical  # literal UTF-8, not \u00e9
