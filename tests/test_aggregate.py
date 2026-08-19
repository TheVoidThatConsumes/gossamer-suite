"""aggregate() merging behavior — summary recomputation, error and
warning collection, and run_tool's subprocess contract."""

import json
import sys

import pytest

import gossamer.aggregate as agg
from gossamer.aggregate import aggregate, run_tool
from gossamer.registry import ToolSpec
from gossamer.validate import validate_report

SEVERITIES = agg.SEVERITIES


def _envelope(tool="faketool", findings=None, summary=None, warnings=None):
    return {
        "schema_version": "1.0",
        "tool": tool,
        "timestamp": "2026-08-19T08:00:00Z",
        "repo": ".",
        "findings": findings or [],
        "summary": summary or {s: 0 for s in SEVERITIES} | {"total": 0},
        **({"warnings": warnings} if warnings is not None else {}),
    }


def _finding(sev="INFO", non_scored=None):
    f = {"id": "FT-X-001", "severity": sev, "category": "x", "title": "t", "location": "l"}
    if non_scored is not None:
        f["non_scored"] = non_scored
    return f


class TestAggregateSummary:
    def test_summary_recomputed_from_findings_not_tool_claims(self, monkeypatch):
        """A tool's own summary is not trusted -- counts come from the
        merged findings, so a stale/lying tool summary can't poison the
        gate. Regression for the old sum-of-tool-summaries behavior."""
        lying = {s: 99 for s in SEVERITIES} | {"total": 99}
        envelope = _envelope(
            findings=[_finding("CRITICAL"), _finding("INFO", non_scored=True)],
            summary=lying,
        )
        monkeypatch.setattr(agg, "installed_tools", lambda: [ToolSpec("faketool", "faketool", (), "FT-")])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo: envelope)

        report = aggregate(repo=".")
        assert report["summary"] == {
            "CRITICAL": 1, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 1,
            "total": 2, "non_scored_count": 1,
        }

    def test_empty_run_summary(self, monkeypatch):
        monkeypatch.setattr(agg, "installed_tools", lambda: [])
        report = aggregate(repo=".")
        assert report["summary"] == {
            "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0,
            "total": 0, "non_scored_count": 0,
        }
        assert report["tools_run"] == []

    def test_unknown_severity_does_not_crash(self, monkeypatch):
        envelope = _envelope(findings=[{"id": "FT-X-001", "severity": "BOGUS", "category": "x",
                                        "title": "t", "location": "l"}])
        monkeypatch.setattr(agg, "installed_tools", lambda: [ToolSpec("faketool", "faketool", (), "FT-")])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo: envelope)
        report = aggregate(repo=".")
        assert report["summary"]["total"] == 1
        assert report["summary"]["CRITICAL"] == 0


class TestAggregateErrorsAndWarnings:
    def test_failed_tool_recorded_as_error_not_crash(self, monkeypatch):
        monkeypatch.setattr(agg, "installed_tools", lambda: [ToolSpec("faketool", "faketool", (), "FT-")])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo: agg._error_envelope(spec, "boom"))
        report = aggregate(repo=".")
        assert report["errors"] == [{"tool": "faketool", "reason": "boom"}]
        assert report["findings"] == []

    def test_tool_warnings_forwarded_with_tool_name(self, monkeypatch):
        envelope = _envelope(warnings=["workflow tamper detected"])
        monkeypatch.setattr(agg, "installed_tools", lambda: [ToolSpec("faketool", "faketool", (), "FT-")])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo: envelope)
        report = aggregate(repo=".")
        assert report["warnings"] == ["faketool: workflow tamper detected"]

    def test_aggregate_output_conforms_to_aggregate_schema(self, monkeypatch):
        """aggregate()'s output must always validate against
        aggregate-report.schema.json -- this is the path Web validates."""
        monkeypatch.setattr(agg, "installed_tools", lambda: [ToolSpec("faketool", "faketool", (), "FT-")])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo: _envelope(
            findings=[_finding("HIGH"), _finding("INFO", non_scored=True)],
            warnings=["w1"],
        ))
        report = aggregate(repo=".")
        assert validate_report(report, kind="aggregate") == []


class TestRunTool:
    def _spec(self, code):
        return ToolSpec(name="faketool", command=sys.executable,
                        audit_args=("-c", code), id_prefix="FT-")

    def test_parses_stdout_json(self, tmp_path):
        code = "import json; print(json.dumps({'findings': [], 'summary': {'total': 0}}))"
        envelope = run_tool(self._spec(code), str(tmp_path))
        assert envelope["findings"] == []
        assert envelope["tool"] == "faketool"  # setdefault attribution

    def test_non_json_output_includes_stderr_tail_in_reason(self, tmp_path):
        code = "import sys; print('oops: no baseline set', file=sys.stderr)"
        envelope = run_tool(self._spec(code), str(tmp_path))
        assert envelope["error"]
        assert "non-JSON output" in envelope["error"]
        assert "no baseline set" in envelope["error"]

    def test_missing_command_reports_not_installed(self, tmp_path):
        spec = ToolSpec("ghost", "definitely-not-a-real-command-xyz", (), "GH-")
        envelope = run_tool(spec, str(tmp_path))
        assert envelope["error"] == "not installed"

    def test_timeout_reported(self, tmp_path, monkeypatch):
        import subprocess
        spec = ToolSpec("slow", sys.executable, ("-c", "pass"), "SL-")
        monkeypatch.setattr(agg.subprocess, "run",
                            lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd="x", timeout=300)))
        envelope = run_tool(spec, str(tmp_path))
        assert "timed out" in envelope["error"]
