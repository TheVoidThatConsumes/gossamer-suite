#!/usr/bin/env python3
"""
gossamer-suite build health check.

Run this against the repo after any change, before considering a build "done".
Exits non-zero if anything fails. Intended to be wired into CI later
(Phase 4), but works standalone right now.

Usage:
    python3 scripts/check_build.py
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
FAILURES: list[str] = []
CHECKS: list = []  # (name, fn) pairs, run in registration order


def check(name: str):
    def decorator(fn):
        CHECKS.append((name, fn))
        return fn
    return decorator


def run_checks():
    for name, fn in CHECKS:
        try:
            fn()
            print(f"  [pass] {name}")
        except AssertionError as e:
            print(f"  [FAIL] {name} — {e}")
            FAILURES.append(name)
        except Exception as e:
            print(f"  [FAIL] {name} — unexpected error: {e}")
            FAILURES.append(name)


# ---------------------------------------------------------------------------
# 1. Schema itself is well-formed and internally consistent
# ---------------------------------------------------------------------------

@check("schema file is valid JSON and valid JSON Schema")
def _():
    from jsonschema.validators import Draft202012Validator
    schema_path = ROOT / "schema" / "finding-envelope.schema.json"
    assert schema_path.exists(), f"missing {schema_path}"
    schema = json.loads(schema_path.read_text())
    Draft202012Validator.check_schema(schema)  # raises if malformed


@check("category taxonomy is valid JSON with unique slugs")
def _():
    cat_path = ROOT / "schema" / "categories.json"
    assert cat_path.exists(), f"missing {cat_path}"
    data = json.loads(cat_path.read_text())
    slugs = [c["slug"] for c in data["categories"]]
    assert len(slugs) == len(set(slugs)), "duplicate category slugs found"


# ---------------------------------------------------------------------------
# 2. A known-good sample report validates; a known-bad one is rejected
#    (regression guard against a validator that silently stops validating)
# ---------------------------------------------------------------------------

@check("validator accepts a conformant sample report")
def _():
    sys.path.insert(0, str(ROOT))
    from gossamer.validate import validate_report
    sample = {
        "schema_version": "1.0", "tool": "pipewatch", "timestamp": "2026-08-04T08:00:00Z",
        "repo": ".", "findings": [
            {"id": "PW-INJ-001", "severity": "CRITICAL", "category": "pull-request-target",
             "title": "x", "location": "ci.yml:1"}
        ],
        "summary": {"total": 1, "CRITICAL": 1, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0},
    }
    errors = validate_report(sample)
    assert errors == [], f"conformant sample was rejected: {errors}"


@check("validator rejects a non-conformant sample report")
def _():
    from gossamer.validate import validate_report
    bad = {"tool": "pipewatch", "findings": [{"severity": "NOT_REAL"}]}
    errors = validate_report(bad)
    assert errors, "malformed sample was incorrectly accepted"


# ---------------------------------------------------------------------------
# 3. CLI actually runs and exits with the codes it promises
# ---------------------------------------------------------------------------

@check("`gossamer status` runs without crashing")
def _():
    result = subprocess.run(
        [sys.executable, "-m", "gossamer.cli", "status"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, f"exited {result.returncode}: {result.stderr}"


@check("`gossamer audit` degrades gracefully with zero tools installed")
def _():
    result = subprocess.run(
        [sys.executable, "-m", "gossamer.cli", "audit"],
        cwd=ROOT, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin"},  # strip PATH so no suite tools are found
    )
    assert result.returncode == 0, "audit should not crash when no tools are installed"
    assert "no tools run" in result.stdout or "no findings" in result.stdout


# ---------------------------------------------------------------------------
# 4. Architecture invariants — the things this whole suite design rests on
# ---------------------------------------------------------------------------

@check("registry.py is the only file referencing suite tool names")
def _():
    """
    Cheap guard against tool-specific logic leaking into aggregate.py/cli.py.
    If this starts failing, something is special-casing a tool by name
    outside the registry, which defeats the point of having one.

    Note: this is a crude string match, not AST-aware — it will sometimes
    flag a comment or docstring that merely mentions a tool name as an
    example, not real logic. Check the actual line before treating a
    failure here as real; that's a two-second look, not a bug in the check.
    """
    tool_names = ["tokenwatch", "pipewatch", "vsac", "molt"]
    offenders = []
    for pyfile in (ROOT / "gossamer").glob("*.py"):
        if pyfile.name == "registry.py":
            continue
        text = pyfile.read_text()
        for name in tool_names:
            if name in text.lower():
                offenders.append(f"{pyfile.name} mentions '{name}'")
    assert not offenders, "; ".join(offenders)


@check("no network-related imports outside validate/aggregate's subprocess use")
def _():
    """
    Guards the 'the web never touches the network' invariant at the
    meta-package level. requests/urllib/socket should not appear here —
    this package aggregates local tool output, it doesn't fetch anything.
    """
    banned = ["requests", "urllib.request", "http.client", "socket"]
    offenders = []
    for pyfile in (ROOT / "gossamer").glob("*.py"):
        text = pyfile.read_text()
        for b in banned:
            if f"import {b}" in text or f"from {b}" in text:
                offenders.append(f"{pyfile.name} imports {b}")
    assert not offenders, "; ".join(offenders)


# ---------------------------------------------------------------------------

def main():
    print("gossamer-suite build check\n")
    run_checks()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed: {', '.join(FAILURES)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())