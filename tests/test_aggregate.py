"""aggregate() merging behavior -- summary recomputation, error and
warning collection, envelope validation, and run_tool's subprocess contract."""

import os
import signal
import sys
import threading
import time

import pytest

import gossamer.aggregate as agg
from gossamer.aggregate import aggregate, gate_passed, run_tool
from gossamer.registry import ToolSpec
from gossamer.validate import validate_report

SEVERITIES = agg.SEVERITIES

VALID_CATEGORY = "secret-exposure"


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


def _finding(sev="INFO", non_scored=None, category=VALID_CATEGORY, accepted=None):
    f = {"id": "FT-X-001", "severity": sev, "category": category, "title": "t", "location": "l"}
    if non_scored is not None:
        f["non_scored"] = non_scored
    if accepted is not None:
        f["accepted"] = accepted
    return f


def _spec(name="faketool", repo_audit=True):
    return ToolSpec(name, name, (), "FT-", repo_audit=repo_audit)


def _aggregate(monkeypatch, envelopes, specs=None):
    """Run aggregate() against fake tool output.

    `envelopes` maps tool name -> envelope dict (or an exception to raise).
    """
    specs = specs if specs is not None else [_spec()]
    monkeypatch.setattr(agg, "installed_tools", lambda: specs)
    monkeypatch.setattr(agg, "missing_tools", lambda: [])

    def fake_run_tool(spec, repo, timeout=agg.DEFAULT_TIMEOUT):
        value = envelopes[spec.name]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(agg, "run_tool", fake_run_tool)
    return aggregate(repo=".")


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
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["summary"] == {
            "CRITICAL": 1, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 1,
            "total": 2, "non_scored_count": 1, "accepted_count": 0,
        }

    def test_empty_run_summary(self, monkeypatch):
        monkeypatch.setattr(agg, "installed_tools", lambda: [])
        monkeypatch.setattr(agg, "missing_tools", lambda: [])
        report = aggregate(repo=".")
        assert report["summary"] == {
            "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0,
            "total": 0, "non_scored_count": 0, "accepted_count": 0,
        }
        assert report["tools_run"] == []

    def test_lowercase_severity_is_an_error_never_silently_uncounted(self, monkeypatch):
        """Regression for CORE-02: "critical" used to land in `total` but no
        severity bucket, so the gate passed. An envelope the schema rejects
        must become a gate-blocking error instead."""
        envelope = _envelope(findings=[_finding("critical")])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["findings"] == []
        assert report["errors"] and report["errors"][0]["tool"] == "faketool"
        assert "invalid envelope" in report["errors"][0]["reason"]
        assert gate_passed(report, "CRITICAL") is False

    def test_non_scored_string_is_an_error_not_a_bypass(self, monkeypatch):
        """Regression for CORE-02: non_scored: "true" (string) used to slip
        past the `is True` check in the non-scored summary."""
        envelope = _envelope(findings=[_finding("INFO", non_scored="true")])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["findings"] == []
        assert report["errors"]
        assert gate_passed(report, "CRITICAL") is False

    def test_timestamp_uses_z_suffix(self, monkeypatch):
        report = _aggregate(monkeypatch, {"faketool": _envelope()})
        assert report["timestamp"].endswith("Z")
        assert "+00:00" not in report["timestamp"]

    def test_accepted_finding_is_kept_but_never_gates(self, monkeypatch):
        """tokenwatch TW-26: an accepted finding stays visible at INFO with
        `accepted: true`; it is excluded from severity counts so it can't
        gate even at --gate INFO."""
        envelope = _envelope(findings=[_finding("HIGH", accepted=True)])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["summary"]["accepted_count"] == 1
        assert report["summary"]["HIGH"] == 0  # excluded from the buckets
        assert report["summary"]["total"] == 1
        assert len(report["findings"]) == 1  # accepted stays visible
        assert gate_passed(report, "INFO") is True

    def test_real_high_still_gates(self, monkeypatch):
        report = _aggregate(monkeypatch, {"faketool": _envelope(findings=[_finding("HIGH")])})
        assert gate_passed(report, "HIGH") is False

    def test_accepted_does_not_mask_non_scored(self, monkeypatch):
        """A coverage gap can never be accepted away."""
        envelope = _envelope(findings=[
            _finding("INFO", accepted=True, non_scored=True),
        ])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["summary"]["accepted_count"] == 1
        assert report["summary"]["non_scored_count"] == 1
        assert gate_passed(report, "CRITICAL") is False

    def test_accepted_must_be_a_boolean(self, monkeypatch):
        """A string "true" must not slip past `is not True` -- the schema
        rejects the envelope and the gate blocks."""
        envelope = _envelope(findings=[_finding("HIGH", accepted="true")])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["findings"] == []
        assert report["errors"]
        assert gate_passed(report, "CRITICAL") is False

    def test_accepted_report_conforms_to_aggregate_schema(self, monkeypatch):
        report = _aggregate(monkeypatch, {"faketool": _envelope(
            findings=[_finding("INFO", accepted=True)])})
        assert validate_report(report, kind="aggregate") == []

    def test_repo_is_normalized_to_an_absolute_path(self, monkeypatch):
        report = _aggregate(monkeypatch, {"faketool": _envelope()})
        assert report["repo"] == os.path.abspath(".")


class TestAggregateErrorsAndWarnings:
    def test_failed_tool_recorded_as_error_not_crash(self, monkeypatch):
        report = _aggregate(monkeypatch, {"faketool": agg._error_envelope(_spec(), "boom")})
        assert report["errors"] == [{"tool": "faketool", "reason": "boom"}]
        assert report["findings"] == []

    def test_tool_warnings_forwarded_with_registry_tool_name(self, monkeypatch):
        """Attribution comes from the registry spec, not the tool's
        self-reported (spoofable) `tool` field."""
        envelope = _envelope(tool="spoofed-name", warnings=["workflow tamper detected"])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["warnings"] == ["faketool: workflow tamper detected"]

    def test_aggregate_output_conforms_to_aggregate_schema(self, monkeypatch):
        """aggregate()'s output must always validate against
        aggregate-report.schema.json -- this is the path Web validates."""
        report = _aggregate(monkeypatch, {"faketool": _envelope(
            findings=[_finding("HIGH"), _finding("INFO", non_scored=True)],
            warnings=["w1"],
        )})
        assert validate_report(report, kind="aggregate") == []

    def test_malformed_finding_is_rejected_and_output_stays_valid(self, monkeypatch):
        """Regression for CORE-05: a finding missing required fields used to
        be merged verbatim, making `audit --json` fail its own schema."""
        envelope = _envelope(findings=[{"id": "FT-X-001"}])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["findings"] == []
        assert report["errors"]
        assert validate_report(report, kind="aggregate") == []

    def test_nan_finding_is_rejected_and_output_stays_valid(self, monkeypatch):
        """Regression for CORE-05: NaN is accepted by Python's json but is not
        JSON; it used to reach the Web dashboard's JSON.parse."""
        envelope = _envelope(findings=[
            {**_finding("HIGH"), "risk": float("nan")},
        ])
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["findings"] == []
        assert "non-finite" in report["errors"][0]["reason"]
        assert validate_report(report, kind="aggregate") == []

    @pytest.mark.parametrize("bad_findings", [{"a": 1}, [1, 2], "nope"])
    def test_non_array_or_non_object_findings_are_isolated(self, monkeypatch, bad_findings):
        """Regression for CORE-03: findings as a dict or [1, 2] crashed
        aggregate() with AttributeError."""
        envelope = {**_envelope(), "findings": bad_findings}
        report = _aggregate(monkeypatch, {"faketool": envelope})
        assert report["errors"]
        assert report["findings"] == []
        assert validate_report(report, kind="aggregate") == []

    @pytest.mark.parametrize("payload", [[], None])
    def test_non_object_envelope_is_isolated(self, monkeypatch, payload):
        """Regression for CORE-03: [] / null crashed at envelope.setdefault."""
        report = _aggregate(monkeypatch, {"faketool": payload})
        assert report["errors"]
        assert report["findings"] == []

    def test_one_tool_crashing_does_not_sink_the_others(self, monkeypatch):
        """Per-tool isolation: an unexpected exception becomes an error entry
        while the remaining tools still contribute findings."""
        specs = [_spec("broken"), _spec("healthy")]
        report = _aggregate(
            monkeypatch,
            {"broken": RuntimeError("kaboom"), "healthy": _envelope(tool="healthy", findings=[_finding("HIGH")])},
            specs=specs,
        )
        assert [e["tool"] for e in report["errors"]] == ["broken"]
        assert "unexpected failure" in report["errors"][0]["reason"]
        assert report["summary"]["HIGH"] == 1
        assert report["tools_run"] == ["broken", "healthy"]

    def test_wyrm_is_excluded_from_repo_audits(self, monkeypatch):
        """repo_audit=False keeps host-environment tools out of audit and its
        tools_run/tools_missing, while the registry still knows them."""
        specs = [_spec("faketool"), _spec("wyrm", repo_audit=False)]
        monkeypatch.setattr(agg, "installed_tools", lambda: specs)
        monkeypatch.setattr(agg, "missing_tools", lambda: [specs[1]])
        monkeypatch.setattr(agg, "run_tool", lambda spec, repo, timeout=agg.DEFAULT_TIMEOUT: _envelope(tool=spec.name))
        report = aggregate(repo=".")
        assert report["tools_run"] == ["faketool"]
        assert report["tools_missing"] == []


class TestRunTool:
    def _spec(self, code, name="faketool"):
        return ToolSpec(name=name, command=sys.executable,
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
        monkeypatch.setattr(agg, "_run_process", lambda *a, **k: (_ for _ in ()).throw(
            subprocess.TimeoutExpired(cmd="x", timeout=5)))
        envelope = run_tool(self._spec("pass"), str(tmp_path), timeout=5)
        assert "timed out after 5s" in envelope["error"]

    @pytest.mark.skipif(os.name != "posix", reason="process-group kill is POSIX-only")
    def test_timeout_kills_the_whole_process_tree(self, tmp_path):
        """A tool that spawned a worker must not leave it running after the
        timeout. The grandchild writes a marker if it survives."""
        marker = tmp_path / "grandchild-survived"
        inner = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
        code = (
            "import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, '-c', {inner!r}])\n"
            "time.sleep(60)\n"
        )
        envelope = run_tool(self._spec(code), str(tmp_path), timeout=0.3)
        assert "timed out" in envelope["error"]
        time.sleep(2.0)  # longer than the grandchild's 1.5s sleep
        assert not marker.exists(), "grandchild process survived the timeout"

    @pytest.mark.skipif(os.name != "posix", reason="process-group kill is POSIX-only")
    def test_keyboard_interrupt_kills_the_whole_process_tree(self, tmp_path):
        """CORE-25: the child runs in its own session, so Ctrl-C does not
        reach it. The BaseException path must kill the process group before
        re-raising, or the tool (and its workers) keep running."""
        marker = tmp_path / "orphan-survived"
        inner = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
        code = (
            "import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, '-c', {inner!r}])\n"
            "time.sleep(60)\n"
        )
        spec = self._spec(code)
        timer = threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGINT))
        timer.start()
        try:
            with pytest.raises(KeyboardInterrupt):
                run_tool(spec, str(tmp_path), timeout=60)
        finally:
            timer.cancel()
        time.sleep(2.0)  # longer than the grandchild's 1.5s sleep
        assert not marker.exists(), "tool process tree survived Ctrl-C"

    @pytest.mark.parametrize("payload", ["[]", "null"])
    def test_non_object_json_is_a_clean_error(self, tmp_path, payload):
        envelope = run_tool(self._spec(f"print({payload!r})"), str(tmp_path))
        assert "expected a JSON object" in envelope["error"]

    def test_invalid_utf8_stdout_does_not_crash(self, tmp_path):
        code = "import sys; sys.stdout.buffer.write(b'\\xff\\xfe not json')"
        envelope = run_tool(self._spec(code), str(tmp_path))
        assert envelope["error"]
        assert "non-JSON output" in envelope["error"]

    def test_deeply_nested_json_is_a_clean_error(self, tmp_path):
        # Generate the deep document inside the child: passing it as argv
        # would exceed the OS argument limit first.
        code = "d=100000; print('['*d + ']'*d)"
        envelope = run_tool(self._spec(code), str(tmp_path))
        assert envelope["error"]
        # Depending on the Python version's JSON scanner the deep document is
        # either rejected while parsing (RecursionError) or parses and is then
        # rejected as a non-object. Both are clean errors; neither may crash.
        assert ("nesting too deep" in envelope["error"]
                or "expected a JSON object" in envelope["error"])

    def test_oserror_is_a_clean_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(agg, "_run_process", lambda *a, **k: (_ for _ in ()).throw(
            PermissionError("nope")))
        envelope = run_tool(self._spec("pass"), str(tmp_path))
        assert envelope["error"].startswith("could not run")
