"""Guards for specs/iamjson-canonical-form.md and its reference fixture.

The fixture is the authority for the spec's example hash: the spec text
points at it instead of hardcoding a digest, so this test is what keeps the
document, the canonical string, and the SHA-256 from drifting apart.

The canonicalizer under test is specs/reference/iamjson_canonical.py, the
executable definition shared by the spec and the tests (BM-I1/BM-I2).
"""

import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "specs" / "iamjson-canonical-form.md"
FIXTURE = ROOT / "specs" / "fixtures" / "iamjson-canonical-form.reference.json"

sys.path.insert(0, str(ROOT / "specs" / "reference"))

import iamjson_canonical as canon  # noqa: E402

_DATA = json.loads(FIXTURE.read_text())


def _utf16_key(value):
    return value.encode("utf-16-be")


def test_spec_header_points_at_the_real_file():
    text = SPEC.read_text()
    assert "specs/iamjson-canonical-form.md" in text
    assert "iam-json-canonical-form.md" not in text


def test_spec_does_not_hardcode_a_placeholder_hash():
    assert "e3b0" not in SPEC.read_text()


def test_spec_is_frozen():
    # BM-I1: the ordering decision is frozen; changing it needs a new version.
    text = SPEC.read_text()
    assert "**Status:** Frozen v1.0" in text
    assert "Frozen decision (v1.0): code point order" in text


def test_reference_vector_canonical_and_hash():
    vector = _DATA["vector"]
    assert canon.canonicalize(vector["input"]) == vector["canonical"]
    assert canon.canonical_hash(vector["input"]) == vector["sha256"]


def test_numeric_equivalence_pairs():
    pairs = _DATA["numeric_equivalence"]["pairs"]
    assert pairs
    for pair in pairs:
        rendered = {canon.number_to_json(v) for v in pair["values"]}
        assert rendered == {pair["canonical"]}, pair


def test_unicode_serialization_is_not_ascii_escaped():
    case = _DATA["unicode_serialization"]
    canonical = canon.canonicalize(case["input"])
    assert canonical == case["canonical"]
    assert "é" in canonical  # literal UTF-8, not \u00e9


def test_key_ordering_is_code_point_not_utf16():
    """BM-I1: the frozen decision, discriminated by RFC 8785's own sort sample."""
    case = _DATA["key_ordering"]
    code_point = sorted(case["keys"])
    utf16 = sorted(case["keys"], key=_utf16_key)
    assert code_point == case["code_point_order"]
    assert utf16 == case["rfc8785_utf16_order"]
    assert code_point != utf16  # this sample must distinguish the two orders

    single = {key: 1 for key in case["keys"]}
    expected = "{" + ",".join(
        canon._string(key) + ":1" for key in case["code_point_order"]) + "}"
    assert canon.canonicalize(single) == expected


def test_non_bmp_key_ordering_is_pinned():
    case = _DATA["key_ordering"]["non_bmp_collision"]
    assert canon.canonicalize(case["input"]) == case["canonical"]
    # serialize() always sorts by code point, so build the UTF-16 variant by hand.
    utf16 = "{" + ",".join(
        canon._string(k) + ":" + canon.number_to_json(v)
        for k, v in sorted(case["input"].items(), key=lambda kv: _utf16_key(kv[0]))
    ) + "}"
    assert utf16 == case["utf16_would_be"]
    assert case["canonical"] != case["utf16_would_be"]


@pytest.mark.parametrize("vector", _DATA["rfc8785_numbers"]["vectors"],
                         ids=lambda v: v["ieee754"])
def test_rfc8785_number_serialization(vector):
    value = struct.unpack(">d", bytes.fromhex(vector["ieee754"]))[0]
    assert canon.number_to_json(value) == vector["json"]


def test_arrays_are_preserved_not_sorted():
    assert canon.canonicalize({"a": [2, 1, {"z": 0, "a": 1}]}) == '{"a":[2,1,{"a":1,"z":0}]}'


def test_top_level_id_is_stripped_only():
    case = _DATA["strip_top_level_id"]
    assert canon.canonicalize(case["input"]) == case["canonical"]


@pytest.mark.parametrize("name", sorted(_DATA["rejected_inputs"]))
def test_rejected_inputs_have_no_canonical_form(name):
    with pytest.raises(canon.CanonicalizationError):
        canon.parse(_DATA["rejected_inputs"][name])


# ---------------------------------------------------------------------------
# BM-I3: baseline record/check drift detection (specs/reference/baseline.py)
# ---------------------------------------------------------------------------

import baseline as iam_baseline  # noqa: E402


def _policy(path, sid="A"):
    path.write_text(json.dumps({"Version": "2012-10-17", "Statement": [
        {"Sid": sid, "Effect": "Allow", "Action": "s3:GetObject", "Resource": "*"}]}))
    return path


def _run(capsys, *argv):
    code = iam_baseline.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_baseline_record_then_check_is_clean(tmp_path, capsys):
    policy = _policy(tmp_path / "p.json")
    baseline = tmp_path / "b.json"
    assert _run(capsys, "record", "--baseline", str(baseline), str(policy))[0] == 0
    data = json.loads(baseline.read_text())
    assert data["spec_version"] == "1.0"
    assert data["entries"][policy.as_posix()]["sha256"] == canon.canonical_hash(
        canon.parse(policy.read_text()))
    code, out, _ = _run(capsys, "check", "--baseline", str(baseline), str(policy))
    assert code == 0 and "clean" in out


def test_baseline_detects_changed_added_and_removed(tmp_path, capsys):
    one = _policy(tmp_path / "one.json", sid="A")
    two = _policy(tmp_path / "two.json", sid="B")
    baseline = tmp_path / "b.json"
    _run(capsys, "record", "--baseline", str(baseline), str(one), str(two))

    _policy(one, sid="CHANGED")
    three = _policy(tmp_path / "three.json")
    code, _, err = _run(capsys, "check", "--baseline", str(baseline),
                        str(one), str(three))
    assert code == 1
    assert "DRIFT changed" in err and "one.json" in err
    assert "DRIFT removed" in err and "two.json" in err
    assert "DRIFT added" in err and "three.json" in err


def test_baseline_strip_field_makes_metadata_irrelevant(tmp_path, capsys):
    policy = _policy(tmp_path / "p.json")
    baseline = tmp_path / "b.json"
    _run(capsys, "record", "--baseline", str(baseline), "--strip-field",
         "Version", str(policy))
    policy.write_text(policy.read_text().replace("2012-10-17", "2008-10-17"))
    assert _run(capsys, "check", "--baseline", str(baseline),
                "--strip-field", "Version", str(policy))[0] == 0
    assert _run(capsys, "check", "--baseline", str(baseline), str(policy))[0] == 1


def test_baseline_rejects_invalid_policy_and_bad_baseline(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"a": 1, "a": 2}')  # duplicate key: no canonical form
    code, _, err = _run(capsys, "record", "--baseline", str(tmp_path / "b.json"), str(bad))
    assert code == 2 and "duplicate object key" in err

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text('{"format_version": 99, "entries": {}}')
    policy = _policy(tmp_path / "p.json")
    code, _, err = _run(capsys, "check", "--baseline", str(corrupt), str(policy))
    assert code == 2 and "unsupported baseline format" in err


def test_baseline_spec_version_mismatch_is_refused(tmp_path, capsys):
    policy = _policy(tmp_path / "p.json")
    baseline = tmp_path / "b.json"
    _run(capsys, "record", "--baseline", str(baseline), str(policy))
    data = json.loads(baseline.read_text())
    for entry in data["entries"].values():
        entry["spec_version"] = "0.9"
    baseline.write_text(json.dumps(data))
    code, _, err = _run(capsys, "check", "--baseline", str(baseline), str(policy))
    assert code == 2 and "spec version" in err
