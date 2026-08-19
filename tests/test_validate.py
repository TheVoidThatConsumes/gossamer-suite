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
                                        "category": "x", "title": "t", "location": "l"}])
        assert validate_report(env, kind="tool")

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
