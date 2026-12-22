"""CLI-level contract tests for cmd_audit / cmd_status / cmd_validate_schema /
cmd_passthrough and argument wiring.

These are the 1:1 regressions for the gate/error/envelope findings
(CORE-01/02/03/05/06) at the layer users and CI actually invoke.
"""

import json
import sys
from argparse import Namespace

import pytest

import gossamer.cli as cli
from gossamer.registry import ToolSpec

from gossamer.aggregate import SEVERITIES


def _summary(**over):
    counts = {s: 0 for s in SEVERITIES}
    counts.update(over)
    counts["total"] = sum(counts[s] for s in SEVERITIES)
    return counts


def _report(**over):
    report = {
        "schema_version": "1.0",
        "suite": "gossamer",
        "timestamp": "2026-08-04T08:00:00Z",
        "repo": "/repo",
        "tools_run": ["faketool"],
        "tools_missing": [],
        "errors": [],
        "warnings": [],
        "findings": [],
        "summary": _summary(),
    }
    report.update(over)
    return report


def _audit_args(**over):
    args = Namespace(repo=".", json=False, gate=None, quiet=True,
                     allow_tool_errors=False, require_tools=False, timeout=300)
    for key, value in over.items():
        setattr(args, key, value)
    return args


class TestCmdAudit:
    def test_missing_repo_exits_2(self, monkeypatch):
        monkeypatch.setattr(cli, "aggregate", lambda **k: pytest.fail("must not run"))
        assert cli.cmd_audit(_audit_args(repo="/definitely/not/here")) == 2

    def test_unreadable_repo_exits_2(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cli.os.path, "isdir", lambda p: True)
        monkeypatch.setattr(cli.os, "access", lambda p, mode: False)
        monkeypatch.setattr(cli, "aggregate", lambda **k: pytest.fail("must not run"))
        assert cli.cmd_audit(_audit_args(repo=str(tmp_path))) == 2

    def test_timeout_is_forwarded_to_aggregate(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(cli, "aggregate",
                            lambda **k: seen.update(k) or _report())
        assert cli.cmd_audit(_audit_args(timeout=17)) == 0
        assert seen["timeout"] == 17

    def test_json_output_is_parseable(self, monkeypatch, capsys):
        monkeypatch.setattr(cli, "aggregate", lambda **k: _report())
        assert cli.cmd_audit(_audit_args(json=True)) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["suite"] == "gossamer"

    def test_json_refuses_nan_with_a_clean_error(self, monkeypatch, capsys):
        """CORE-05: NaN must never reach the Web dashboard's JSON.parse."""
        bad = _report(findings=[{"id": "FT-X-001", "severity": "HIGH", "category": "secret-exposure",
                                 "title": "t", "location": "l", "risk": float("nan")}])
        monkeypatch.setattr(cli, "aggregate", lambda **k: bad)
        assert cli.cmd_audit(_audit_args(json=True)) == 2
        err = capsys.readouterr().err
        assert "refusing to emit" in err
        assert "Traceback" not in err

    def test_gate_fails_on_tool_errors_by_default(self, monkeypatch):
        report = _report(errors=[{"tool": "faketool", "reason": "timed out"}])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args(gate="CRITICAL")) == 1

    def test_allow_tool_errors_opts_out(self, monkeypatch):
        report = _report(errors=[{"tool": "faketool", "reason": "timed out"}])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args(gate="CRITICAL", allow_tool_errors=True)) == 0

    def test_zero_tools_plus_gate_plus_require_tools_fails(self, monkeypatch, capsys):
        """CORE-24: an audit that ran nothing must not satisfy the gate."""
        report = _report(tools_run=[])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args(gate="HIGH", require_tools=True)) == 1

    def test_zero_tools_plus_gate_without_require_tools_stays_graceful(self, monkeypatch):
        report = _report(tools_run=[])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args(gate="HIGH")) == 0

    def test_zero_tools_plus_require_tools_without_gate_fails(self, monkeypatch):
        report = _report(tools_run=[])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args(require_tools=True)) == 1

    def test_plain_audit_exits_1_on_tool_errors(self, monkeypatch):
        report = _report(errors=[{"tool": "faketool", "reason": "boom"}])
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args()) == 1

    def test_plain_audit_is_advisory_for_findings(self, monkeypatch):
        """CORE-13: --gate is opt-in; without it findings do not change the
        exit code (documented in the README)."""
        report = _report(findings=[{"id": "FT-X-001", "severity": "CRITICAL",
                                    "category": "secret-exposure", "title": "t", "location": "l"}],
                         summary=_summary(CRITICAL=1))
        monkeypatch.setattr(cli, "aggregate", lambda **k: report)
        assert cli.cmd_audit(_audit_args()) == 0


class TestCmdStatus:
    def test_lists_all_tools_with_gossamer_suite_hint(self, monkeypatch, capsys):
        """CORE-04: hints must name the real distribution, gossamer-suite."""
        installed = ToolSpec("tokenwatch", "tokenwatch", ("scan", "--json"), "TW-")
        missing = ToolSpec("wyrm", "wyrm", ("audit", "--json"), "WW-", repo_audit=False)
        monkeypatch.setattr(cli, "installed_tools", lambda: [installed])
        monkeypatch.setattr(cli, "missing_tools", lambda: [missing])
        assert cli.cmd_status(Namespace()) == 0
        out = capsys.readouterr().out
        assert "tokenwatch" in out and "wyrm" in out
        assert "pip install gossamer-suite[wyrm]" in out

    def test_empty_status_hint(self, monkeypatch, capsys):
        monkeypatch.setattr(cli, "installed_tools", lambda: [])
        monkeypatch.setattr(cli, "missing_tools", lambda: [])
        assert cli.cmd_status(Namespace()) == 0
        assert "pip install gossamer-suite[full]" in capsys.readouterr().out


class TestCmdValidateSchema:
    def _file(self, tmp_path, payload):
        p = tmp_path / "report.json"
        p.write_text(payload if isinstance(payload, str) else json.dumps(payload))
        return str(p)

    def test_valid_aggregate_file(self, tmp_path, capsys):
        path = self._file(tmp_path, _report())
        assert cli.cmd_validate_schema(Namespace(file=path, kind="aggregate")) == 0
        assert "valid:" in capsys.readouterr().out

    def test_invalid_file_exits_1(self, tmp_path, capsys):
        path = self._file(tmp_path, {"suite": "gossamer"})
        assert cli.cmd_validate_schema(Namespace(file=path, kind="aggregate")) == 1
        assert "invalid:" in capsys.readouterr().out

    def test_null_json_exits_1_without_traceback(self, tmp_path, capsys):
        """CORE-06 at the CLI layer."""
        path = self._file(tmp_path, "null")
        assert cli.cmd_validate_schema(Namespace(file=path, kind=None)) == 1
        out = capsys.readouterr()
        assert "invalid:" in out.out
        assert "Traceback" not in out.out + out.err


class TestCmdPassthrough:
    def test_unknown_tool_exits_2(self, capsys):
        assert cli.cmd_passthrough("not-a-tool", []) == 2
        assert "unknown tool" in capsys.readouterr().err

    def test_forwards_args_and_returncode(self, monkeypatch):
        seen = {}
        spec = ToolSpec("faketool", "faketool", (), "FT-")
        monkeypatch.setitem(cli.REGISTRY, "faketool", spec)
        monkeypatch.setattr(cli.subprocess, "run",
                            lambda cmd: seen.update(cmd=cmd) or Namespace(returncode=7))
        assert cli.cmd_passthrough("faketool", ["--x", "1"]) == 7
        assert seen["cmd"] == ["faketool", "--x", "1"]

    def test_missing_binary_exits_127_with_real_hint(self, monkeypatch, capsys):
        spec = ToolSpec("ghost", "ghost", (), "GH-")
        monkeypatch.setitem(cli.REGISTRY, "ghost", spec)
        monkeypatch.setattr(cli.subprocess, "run",
                            lambda cmd: (_ for _ in ()).throw(FileNotFoundError()))
        assert cli.cmd_passthrough("ghost", []) == 127
        assert "pip install gossamer-suite[ghost]" in capsys.readouterr().err


class TestMainWiring:
    def test_version_flag(self, monkeypatch, capsys):
        """CORE-14."""
        import gossamer
        monkeypatch.setattr(sys, "argv", ["gossamer", "--version"])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 0
        assert gossamer.__version__ in capsys.readouterr().out

    def test_passthrough_dispatched_before_argparse(self, monkeypatch):
        spec = ToolSpec("faketool", "faketool", (), "FT-")
        monkeypatch.setitem(cli.REGISTRY, "faketool", spec)
        monkeypatch.setattr(sys, "argv", ["gossamer", "faketool", "--own-flag"])
        seen = {}
        monkeypatch.setattr(cli, "cmd_passthrough",
                            lambda name, extra: seen.update(name=name, extra=extra) or 5)
        assert cli.main() == 5
        assert seen == {"name": "faketool", "extra": ["--own-flag"]}


class TestCmdExportSchema:
    def test_exports_the_canonical_schemas(self, tmp_path, capsys):
        from gossamer.validate import SCHEMA_DIR
        dest = tmp_path / "schema"
        assert cli.cmd_export_schema(Namespace(dest=str(dest))) == 0
        for name in ("finding-envelope.schema.json",
                     "aggregate-report.schema.json", "categories.json"):
            assert (dest / name).read_bytes() == (SCHEMA_DIR / name).read_bytes()
        assert "exported categories.json" in capsys.readouterr().out

    def test_unwritable_destination_exits_2(self, tmp_path, capsys):
        blocker = tmp_path / "file"
        blocker.write_text("x")
        assert cli.cmd_export_schema(Namespace(dest=str(blocker / "sub"))) == 2
        assert "cannot create" in capsys.readouterr().err

    def test_wired_through_main(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "argv",
                            ["gossamer", "export-schema", "--dest", str(tmp_path / "out")])
        assert cli.main() == 0
        assert (tmp_path / "out" / "finding-envelope.schema.json").is_file()
