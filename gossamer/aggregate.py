"""
Runs every installed suite tool's audit command, merges their report
envelopes into one, and (optionally) applies a severity gate.

Design notes:
- Suite tools exit non-zero when they have findings (by design, per the
  Gossamer philosophy) -- so a non-zero exit code from a tool is NOT
  treated as a crash. We only treat it as a real failure if stdout isn't
  parseable JSON.
- A tool that isn't installed is skipped, not fatal. gossamer degrades
  gracefully to whatever subset of the suite is present.
"""

import json
import subprocess
from datetime import datetime, timezone

from .registry import ToolSpec, installed_tools, missing_tools

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")


def run_tool(spec: ToolSpec, repo: str) -> dict:
    """Run one tool's audit command and return its parsed envelope, or an
    error stub if it couldn't be run/parsed."""
    try:
        proc = subprocess.run(
            [spec.command, *spec.audit_args],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=300,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return _error_envelope(spec, "not installed")
    except subprocess.TimeoutExpired:
        return _error_envelope(spec, "timed out after 300s")

    try:
        envelope = json.loads(proc.stdout)
    except json.JSONDecodeError:
        reason = f"non-JSON output (exit {proc.returncode})"
        # stderr is otherwise dropped, and its tail is usually the fastest
        # way to see why a tool failed to produce an envelope (e.g. pipewatch's
        # "no baseline set" error before it had a --json path).
        stderr_tail = [ln.strip() for ln in (proc.stderr or "").splitlines() if ln.strip()][-3:]
        if stderr_tail:
            reason += f": {'; '.join(stderr_tail)[:300]}"
        return _error_envelope(spec, reason)

    envelope.setdefault("tool", spec.name)
    return envelope


def _error_envelope(spec: ToolSpec, reason: str) -> dict:
    return {
        "tool": spec.name,
        "error": reason,
        "findings": [],
        "summary": {s: 0 for s in SEVERITIES} | {"total": 0},
    }


def aggregate(repo: str = ".") -> dict:
    """Run every installed tool and merge into one gossamer report."""
    tools = installed_tools()
    reports = [run_tool(spec, repo) for spec in tools]

    all_findings = []
    errors = []
    warnings = []

    for report in reports:
        tool_name = report.get("tool", "?")
        if report.get("error"):
            errors.append({"tool": tool_name, "reason": report["error"]})
            continue
        all_findings.extend(report.get("findings", []))
        for w in report.get("warnings", []):
            warnings.append(f"{tool_name}: {w}")

    # Counts are recomputed from the merged findings rather than summed from
    # each tool's own summary -- a stale or inconsistent tool summary would
    # otherwise be carried into the aggregate report (and its gate) verbatim.
    # This also keeps the severity buckets, `total`, and `non_scored_count`
    # provably consistent with the findings list they describe.
    summary = {s: 0 for s in SEVERITIES} | {"total": len(all_findings)}
    for f in all_findings:
        sev = f.get("severity")
        if sev in summary:  # unknown severities stay uncounted, never crash
            summary[sev] += 1
    summary["non_scored_count"] = sum(1 for f in all_findings if f.get("non_scored") is True)

    return {
        "schema_version": "1.0",
        "suite": "gossamer",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "repo": repo,
        "tools_run": [t.name for t in tools],
        "tools_missing": [t.name for t in missing_tools()],
        "errors": errors,
        "warnings": warnings,
        "findings": all_findings,
        "summary": summary,
    }


def gate_passed(report: dict, threshold: str = "HIGH") -> bool:
    """True if no findings at or above the threshold severity, AND no
    non-scored findings exist anywhere in the report. A non-scored finding
    means meaningful evaluation didn't happen for that finding's scope
    (e.g. no cache entry, no baseline, a declined manifest format) --
    fail-closed here regardless of severity threshold, same principle
    already applied per-tool in VSac's and pipewatch's own exit-code
    policies. Without this check, a repo that was never meaningfully
    evaluated (all findings coverage-gap/placeholder-severity) could
    report a passing gate."""
    idx = SEVERITIES.index(threshold)
    blocking = SEVERITIES[: idx + 1]
    severity_ok = all(report["summary"].get(s, 0) == 0 for s in blocking)
    non_scored_ok = report["summary"].get("non_scored_count", 0) == 0
    return severity_ok and non_scored_ok