"""
Runs every installed suite tool's audit command, merges their report
envelopes into one, and (optionally) applies a severity gate.

Design notes:
- Suite tools exit non-zero when they have findings (by design, per the
  Gossamer philosophy) -- so a non-zero exit code from a tool is NOT
  treated as a crash. We only treat it as a real failure if stdout isn't
  parseable JSON, or the parsed envelope doesn't conform to
  finding-envelope.schema.json.
- A tool that isn't installed is skipped, not fatal. gossamer degrades
  gracefully to whatever subset of the suite is present.
- A tool that crashes, times out, emits non-JSON, or emits a malformed
  envelope is recorded in `errors` and its findings are not merged. The
  gate treats any error as blocking unless --allow-tool-errors is passed,
  and --require-tools makes an audit that ran nothing fail the gate.
"""

import json
import math
import os
import signal
import subprocess
from datetime import datetime, timezone

from .registry import ToolSpec, installed_tools, missing_tools
from .validate import validate_report

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")
DEFAULT_TIMEOUT = 300


def _utc_now_iso() -> str:
    """RFC 3339 UTC timestamp with a Z suffix.

    datetime.isoformat() spells UTC as "+00:00", which is equally valid
    RFC 3339 but doesn't match the documented/sample "Z" form. Normalize
    here so every emitted report has one timestamp spelling.
    """
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _kill_process_tree(proc) -> None:
    """Kill the tool and anything it spawned.

    POSIX: signal the whole process group -- start_new_session put the tool
    in its own group, so this reaches its children too. Elsewhere: kill the
    direct child only.
    """
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    else:  # pragma: no cover - non-POSIX fallback
        proc.kill()


def _run_process(cmd: list, cwd: str, timeout: float):
    """Run cmd capturing text output; return (returncode, stdout, stderr).

    On timeout the whole process group is killed, not just the direct
    child -- a tool that spawns a worker (or a shell wrapper) must not
    leave orphans running after gossamer gave up on it. POSIX only; on
    other platforms fall back to killing the child.
    """
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        # A tool can emit arbitrary bytes; never let decoding turn a report
        # into a crash. Undecodable bytes become U+FFFD.
        errors="replace",
        start_new_session=(os.name == "posix"),
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        proc.communicate()  # reap the child and drain the pipes
        raise
    except BaseException:
        # Ctrl-C (KeyboardInterrupt) or any other unwinding. The child is in
        # its own session, so it did NOT receive the terminal's SIGINT --
        # clean it up ourselves before letting the exception propagate.
        _kill_process_tree(proc)
        try:
            proc.communicate()
        except BaseException:
            pass
        raise


def run_tool(spec: ToolSpec, repo: str, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Run one tool's audit command and return its parsed envelope, or an
    error stub if it couldn't be run/parsed."""
    try:
        returncode, stdout, stderr = _run_process(
            [spec.command, *spec.audit_args], repo, timeout
        )
    except FileNotFoundError:
        return _error_envelope(spec, "not installed")
    except subprocess.TimeoutExpired:
        return _error_envelope(spec, f"timed out after {timeout:g}s")
    except OSError as exc:
        # e.g. cwd unreadable/not executable -- degrade to a tool error
        # instead of a traceback out of aggregate().
        return _error_envelope(spec, f"could not run: {exc}")

    try:
        envelope = json.loads(stdout)
    except (json.JSONDecodeError, UnicodeDecodeError):
        reason = f"non-JSON output (exit {returncode})"
        # stderr is otherwise dropped, and its tail is usually the fastest
        # way to see why a tool failed to produce an envelope (e.g. pipewatch's
        # "no baseline set" error before it had a --json path).
        stderr_tail = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()][-3:]
        if stderr_tail:
            reason += f": {'; '.join(stderr_tail)[:300]}"
        return _error_envelope(spec, reason)
    except RecursionError:
        return _error_envelope(spec, f"JSON nesting too deep to parse (exit {returncode})")

    if not isinstance(envelope, dict):
        return _error_envelope(
            spec,
            f"invalid envelope: expected a JSON object, got {type(envelope).__name__}",
        )
    envelope.setdefault("tool", spec.name)
    return envelope


def _error_envelope(spec: ToolSpec, reason: str) -> dict:
    return {
        "tool": spec.name,
        "error": reason,
        "findings": [],
        "summary": {s: 0 for s in SEVERITIES} | {"total": 0},
    }


def _non_finite_paths(value, path: str = "(root)") -> list[str]:
    """Paths of NaN/Infinity values.

    Python's json module accepts these by default even though they are not
    valid JSON; emitting one would break strict consumers (Web's
    JSON.parse). They must be rejected before merging.
    """
    found: list[str] = []
    if isinstance(value, float) and not math.isfinite(value):
        found.append(path)
    elif isinstance(value, dict):
        for key, item in value.items():
            found.extend(_non_finite_paths(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found.extend(_non_finite_paths(item, f"{path}[{i}]"))
    return found


def aggregate(repo: str = ".", timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Run every installed repo-audit tool and merge into one gossamer report.

    Never raises for a single tool's failure: each tool is isolated and a
    crash becomes an `errors` entry.
    """
    repo = os.path.abspath(repo)
    # wyrm (repo_audit=False) describes the host's wireless environment, not
    # this repository -- including it would fail a repo gate for unrelated
    # reasons. It stays available via `gossamer wyrm ...`.
    tools = [spec for spec in installed_tools() if spec.repo_audit]
    reports = []
    for spec in tools:
        try:
            envelope = run_tool(spec, repo, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - one tool must not sink the audit
            envelope = _error_envelope(spec, f"unexpected failure: {type(exc).__name__}: {exc}")
        reports.append((spec, envelope))

    all_findings: list[dict] = []
    errors: list[dict] = []
    warnings: list[str] = []

    for spec, report in reports:
        # Attribution is registry-owned: a tool's self-reported `tool` field
        # is spoofable (wyrm reported "wyrmwood" before 0.5.0), so never
        # trust it for errors or warnings.
        tool_name = spec.name
        if not isinstance(report, dict):
            errors.append({"tool": tool_name,
                           "reason": f"invalid envelope: expected object, got {type(report).__name__}"})
            continue
        if report.get("error"):
            errors.append({"tool": tool_name, "reason": str(report["error"])})
            continue

        envelope_errors = validate_report(report, kind="tool")
        try:
            non_finite = _non_finite_paths(report)
        except RecursionError:
            non_finite = ["(root): nesting too deep to inspect"]
        if envelope_errors or non_finite:
            reason = "invalid envelope"
            if envelope_errors:
                shown = "; ".join(envelope_errors[:5])
                more = f" (+{len(envelope_errors) - 5} more)" if len(envelope_errors) > 5 else ""
                reason += f": {shown}{more}"
            if non_finite:
                reason += f": non-finite number at {non_finite[0]}"
            errors.append({"tool": tool_name, "reason": reason})
            continue

        findings = report.get("findings", [])
        if not isinstance(findings, list):
            errors.append({"tool": tool_name,
                           "reason": f"invalid envelope: findings is {type(findings).__name__}, expected array"})
            continue
        for finding in findings:
            if not isinstance(finding, dict):
                errors.append({"tool": tool_name,
                               "reason": f"invalid envelope: finding is {type(finding).__name__}, expected object"})
                continue
            all_findings.append(finding)

        raw_warnings = report.get("warnings", [])
        if isinstance(raw_warnings, list):
            warnings.extend(f"{tool_name}: {w}" for w in raw_warnings)

    # Counts are recomputed from the merged findings rather than summed from
    # each tool's own summary -- a stale or inconsistent tool summary would
    # otherwise be carried into the aggregate report (and its gate) verbatim.
    # This also keeps the severity buckets, `total`, and `non_scored_count`
    # provably consistent with the findings list they describe.
    summary = {s: 0 for s in SEVERITIES} | {"total": len(all_findings)}
    # Accepted findings (tokenwatch TW-26 baseline: `accepted: true`, kept
    # visible at INFO) never gate. `total` still counts every merged finding;
    # the severity buckets only describe the not-accepted ones.
    scored = [f for f in all_findings if f.get("accepted") is not True]
    for f in scored:
        sev = f.get("severity")
        if sev in SEVERITIES:
            summary[sev] += 1
        else:
            # Envelope validation should make this impossible; if it ever
            # happens, surface it instead of silently undercounting.
            errors.append({"tool": "aggregate",
                           "reason": f"finding {f.get('id', '?')} has unknown severity {sev!r}"})
    summary["accepted_count"] = len(all_findings) - len(scored)
    # Accepted never masks non-scored: coverage gaps are not suppressible,
    # so this counts every finding, accepted or not.
    summary["non_scored_count"] = sum(1 for f in all_findings if f.get("non_scored") is True)

    return {
        "schema_version": "1.0",
        "suite": "gossamer",
        "timestamp": _utc_now_iso(),
        "repo": repo,
        "tools_run": [t.name for t in tools],
        "tools_missing": [t.name for t in missing_tools() if t.repo_audit],
        "errors": errors,
        "warnings": warnings,
        "findings": all_findings,
        "summary": summary,
    }


def gate_passed(report: dict, threshold: str = "HIGH", *,
                allow_tool_errors: bool = False,
                require_tools: bool = False) -> bool:
    """True if no findings at or above the threshold severity, no
    non-scored findings exist anywhere in the report, no tool errors
    occurred, and (when require_tools) at least one tool actually ran.

    A non-scored finding means meaningful evaluation didn't happen for that
    finding's scope (e.g. no cache entry, no baseline, a declined manifest
    format) -- fail-closed here regardless of severity threshold, same
    principle already applied per-tool in VSac's and pipewatch's own
    exit-code policies. Without this check, a repo that was never
    meaningfully evaluated (all findings coverage-gap/placeholder-severity)
    could report a passing gate.

    Tool errors also fail closed by default: a crashed/timed-out/unparseable
    tool means the audit is incomplete, and an incomplete audit must not
    report success. --allow-tool-errors is the explicit opt-out.

    require_tools closes the "nothing ran, so nothing failed" hole: an empty
    audit is not a clean audit.
    """
    idx = SEVERITIES.index(threshold)
    blocking = SEVERITIES[: idx + 1]
    summary = report.get("summary")
    if not isinstance(summary, dict):
        # A report without a summary is malformed; never treat that as clean.
        return False
    severity_ok = all(summary.get(s, 0) == 0 for s in blocking)
    non_scored_ok = summary.get("non_scored_count", 0) == 0
    errors_ok = allow_tool_errors or not report.get("errors")
    tools_ok = (not require_tools) or bool(report.get("tools_run"))
    return severity_ok and non_scored_ok and errors_ok and tools_ok
