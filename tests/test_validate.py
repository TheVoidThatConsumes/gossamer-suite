"""validate_report() — schema conformance for both envelope shapes, kind
detection, the non_scored round-trip, and format enforcement."""

import json

import pytest

from gossamer.validate import detect_schema_kind, validate_file, validate_report

from gossamer.aggregate import SEVERITIES


def _summary(**over):
    counts = {s: 0 for s in SEVERITIES}
    counts.update(over)
    counts["total"] = sum(counts[s] for s in SEVERITIES)
    return counts


def _tool_envelope(**over):
    env = {
        "schema_version": "1.0",
        "tool": "pipewatch",
        "timestamp": "2026-08-04T08:00:00Z",
        "repo": ".",
        "findings": [
            {"id": "PW-INJ-001", "severity": "CRITICAL", "category": "pull-request-target",
             "title": "x", "location": "ci.yml:1"},
        ],
        "summary": _summary(CRITICAL=1),
    }
    env.update(over)
    return env


def _aggregate_envelope(**over):
    env = {
        "schema_version": "1.0",
        "suite": "gossamer",
        "timestamp": "2026-08-04T08:00:00Z",
        "repo": ".",
        "tools_run": ["pipewatch"],
        "tools_missing": [],
        "errors": [],
        "findings": [
            {"id": "PW-INJ-001", "severity": "CRITICAL", "category": "pull-request-target",
             "title": "x", "location": "ci.yml:1"},
        ],
        "summary": _summary(CRITICAL=1),
    }
    env.update(over)
    return env


class TestAcceptance:
    def test_tool_envelope_valid(self):
        assert validate_report(_tool_envelope(), kind="tool") == []

    def test_aggregate_envelope_valid(self):
        assert validate_report(_aggregate_envelope(), kind="aggregate") == []

    def test_non_scored_finding_valid(self):
        env = _tool_envelope(findings=[
            {"id": "VS-GAP-001", "severity": "INFO", "category": "coverage-gap",
             "title": "x", "location": "pkg:1", "non_scored": True},
        ], summary=_summary(INFO=1))
        assert validate_report(env, kind="tool") == []

    def test_basemark_finding_envelope_valid(self):
        """Basemark (BM-) findings use config-drift / config-format-change /
        artifact-integrity / coverage-gap and must validate end-to-end."""
        env = _tool_envelope(tool="basemark", findings=[
            {"id": "BM-DRIFT-001", "severity": "HIGH", "category": "config-drift",
             "title": "drifted", "location": "iam/policy.json",
             "evidence": "baseline abc… -> current def…", "format": "iamjson"},
            {"id": "BM-FMT-001", "severity": "HIGH", "category": "config-format-change",
             "title": "format changed", "location": "pod.yaml"},
            {"id": "BM-GAP-001", "severity": "HIGH", "category": "coverage-gap",
             "title": "unparseable", "location": "broken.json", "non_scored": True},
        ], summary=_summary(HIGH=3))
        assert validate_report(env, kind="tool") == []

    def test_warnings_field_valid(self):
        env = _tool_envelope(warnings=["workflow tamper detected"])
        assert validate_report(env, kind="tool") == []
        agg_env = _aggregate_envelope(warnings=["tokenwatch: workflow tamper detected"])
        assert validate_report(agg_env, kind="aggregate") == []


class TestRejection:
    def test_missing_required_field(self):
        env = _tool_envelope()
        del env["summary"]
        errs = validate_report(env, kind="tool")
        assert errs

    def test_bad_severity_rejected(self):
        env = _tool_envelope(findings=[{"id": "PW-X-001", "severity": "NOT_REAL",
                                        "category": "pull-request-target", "title": "t", "location": "l"}])
        errs = validate_report(env, kind="tool")
        assert any("severity" in e for e in errs)

    def test_bad_timestamp_format_rejected(self):
        env = _tool_envelope(timestamp="not a date")
        errs = validate_report(env, kind="tool")
        assert any("date-time" in e for e in errs)

    def test_z_suffix_timestamp_accepted(self):
        env = _tool_envelope(timestamp="2026-08-04T08:00:00Z")
        assert validate_report(env, kind="tool") == []

    def test_aggregate_rejects_tool_shape(self):
        # A bare tool envelope must not pass as an aggregate report.
        errs = validate_report(_tool_envelope(), kind="aggregate")
        assert errs

    def test_tool_rejects_aggregate_shape(self):
        # A merged report must not pass as a single tool's envelope.
        errs = validate_report(_aggregate_envelope(), kind="tool")
        assert errs


class TestKindDetection:
    def test_aggregate_detected(self):
        assert detect_schema_kind(_aggregate_envelope()) == "aggregate"

    def test_tool_detected(self):
        assert detect_schema_kind(_tool_envelope()) == "tool"

    @pytest.mark.parametrize("value", [None, [], "x", 1])
    def test_non_object_is_not_a_container_error(self, value):
        """CORE-06: `"suite" in None` used to raise TypeError."""
        assert detect_schema_kind(value) == "tool"
        assert validate_report(value)  # clean error, no traceback


class TestCategoryTaxonomy:
    def test_unknown_category_rejected(self):
        """CORE-07: a made-up slug used to validate as valid."""
        env = _tool_envelope(findings=[{
            "id": "PW-X-001", "severity": "INFO", "category": "totally-made-up-category",
            "title": "t", "location": "l",
        }])
        errs = validate_report(env, kind="tool")
        assert any("unknown category" in e for e in errs)

    def test_taxonomy_is_extensible_via_the_json_file(self, tmp_path, monkeypatch):
        """New slugs are added to schema/categories.json, not to code."""
        import shutil
        import gossamer.validate as val
        for name in (val.TOOL_SCHEMA_FILE, val.AGGREGATE_SCHEMA_FILE):
            shutil.copy(val.SCHEMA_DIR / name, tmp_path / name)
        (tmp_path / "categories.json").write_text(json.dumps(
            {"categories": [{"slug": "brand-new-tool-slug", "used_by": ["faketool"]}]}))
        monkeypatch.setattr(val, "SCHEMA_DIR", tmp_path)
        val._load_schema.cache_clear()
        val._registry.cache_clear()
        val.category_slugs.cache_clear()
        try:
            env = _tool_envelope(findings=[{
                "id": "PW-X-001", "severity": "INFO", "category": "brand-new-tool-slug",
                "title": "t", "location": "l",
            }])
            assert validate_report(env, kind="tool") == []
        finally:
            val._load_schema.cache_clear()
            val._registry.cache_clear()
            val.category_slugs.cache_clear()


class TestValidateFile:
    def test_valid_file(self, tmp_path):
        p = tmp_path / "report.json"
        p.write_text(json.dumps(_tool_envelope()))
        assert validate_file(str(p)) == []

    def test_invalid_json(self, tmp_path):
        p = tmp_path / "report.json"
        p.write_text("{not json")
        assert "not valid JSON" in validate_file(str(p))[0]

    def test_missing_file(self):
        assert "file not found" in validate_file("/nonexistent/report.json")[0]

    def test_null_json_is_a_clean_error(self, tmp_path):
        """CORE-06: null used to raise TypeError in detect_schema_kind."""
        p = tmp_path / "null.json"
        p.write_text("null")
        errors = validate_file(str(p))
        assert errors and "must be a JSON object" in errors[0]

    def test_binary_file_is_a_clean_error(self, tmp_path):
        """CORE-06: binary used to raise UnicodeDecodeError."""
        p = tmp_path / "binary.json"
        p.write_bytes(b"\xff\xfe\x00\x01")
        errors = validate_file(str(p))
        assert errors and "not UTF-8" in errors[0]

    def test_directory_is_a_clean_error(self, tmp_path):
        """CORE-06: a directory used to raise IsADirectoryError."""
        errors = validate_file(str(tmp_path))
        assert errors and "not a file" in errors[0]

    def test_unreadable_file_is_a_clean_error(self, tmp_path):
        p = tmp_path / "report.json"
        p.write_text("{}")
        p.chmod(0o000)
        try:
            errors = validate_file(str(p))
        finally:
            p.chmod(0o644)
        # root can read anything; only assert the clean-error contract when
        # the OS actually denies access.
        assert errors == [] or "permission denied" in errors[0]
