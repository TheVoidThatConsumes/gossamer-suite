#!/usr/bin/env python3
"""
gossamer-suite build health check.

Run this against the repo after any change, before considering a build "done".
Exits non-zero if anything fails. Intended to be wired into CI later
(Phase 4), but works standalone right now.

Usage:
    python3 scripts/check_build.py
"""

import ast
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tokenize
import tomllib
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
    pattern = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
    for entry in data["categories"]:
        assert pattern.match(entry["slug"]), f"slug does not match the schema pattern: {entry['slug']!r}"
        assert isinstance(entry.get("used_by"), list) and entry["used_by"], \
            f"{entry['slug']}: used_by must be a non-empty list"
        assert all(isinstance(t, str) and t for t in entry["used_by"]), \
            f"{entry['slug']}: used_by entries must be non-empty strings"


@check("validator rejects a finding with an unknown category slug")
def _():
    sys.path.insert(0, str(ROOT))
    from gossamer.validate import validate_report
    sample = {
        "schema_version": "1.0", "tool": "pipewatch", "timestamp": "2026-08-04T08:00:00Z",
        "repo": ".", "findings": [
            {"id": "PW-X-001", "severity": "INFO", "category": "totally-made-up-category",
             "title": "x", "location": "ci.yml:1"}
        ],
        "summary": {"total": 1, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 1},
    }
    errors = validate_report(sample)
    assert any("unknown category" in e for e in errors), \
        f"unknown category was accepted: {errors}"


@check("both schemas declare the same schema_version")
def _():
    tool = json.loads((ROOT / "schema" / "finding-envelope.schema.json").read_text())
    agg = json.loads((ROOT / "schema" / "aggregate-report.schema.json").read_text())
    tv = tool["properties"]["schema_version"]["const"]
    av = agg["properties"]["schema_version"]["const"]
    assert tv == av, f"schema_version drift: finding-envelope={tv!r} aggregate={av!r}"


@check("both package metadata declare an SPDX license and project URLs")
def _():
    for rel in ("pyproject.toml", "packages/gossamer-web/pyproject.toml"):
        project = tomllib.loads((ROOT / rel).read_text())["project"]
        license_value = project.get("license")
        assert isinstance(license_value, str) and license_value.strip(), \
            f"{rel}: license must be a PEP 639 SPDX expression string"
        urls = project.get("urls") or {}
        for key in ("Homepage", "Source", "Bug Tracker"):
            assert urls.get(key), f"{rel}: missing project URL {key!r}"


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
    # Isolate PATH to an empty directory instead of assuming a system path
    # has no suite tools -- wyrm (or any member) may be installed in
    # /usr/bin or /usr/local/bin on the host running this check.
    with tempfile.TemporaryDirectory() as empty_bin:
        env = {**os.environ, "PATH": empty_bin}
        result = subprocess.run(
            [sys.executable, "-m", "gossamer.cli", "audit"],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
    assert result.returncode == 0, f"audit should not crash when no tools are installed: {result.stderr}"
    assert "no tools run" in result.stdout or "no findings" in result.stdout, result.stdout


# ---------------------------------------------------------------------------
# 4. Architecture invariants — the things this whole suite design rests on
# ---------------------------------------------------------------------------

@check("registry.py is the only file referencing suite tool names")
def _():
    """
    Cheap guard against tool-specific logic leaking into aggregate.py/cli.py.
    If this starts failing, something is special-casing a tool by name
    outside the registry, which defeats the point of having one.

    Comments and docstrings are blanked out before matching: tool names in
    prose (module docstrings, inline comments) are expected and fine. What
    this flags is executable code or non-docstring string literals (CLI
    output, error messages) that special-case a tool by name.
    """
    # Derived from the registry so adding/removing a suite member never
    # leaves this check silently guarding the wrong list.
    sys.path.insert(0, str(ROOT))
    from gossamer.registry import REGISTRY
    tool_names = list(REGISTRY)
    offenders = []
    for pyfile in (ROOT / "gossamer").glob("*.py"):
        if pyfile.name == "registry.py":
            continue
        text = pyfile.read_text()
        stripped = _strip_comments_and_docstrings(text)
        for name in tool_names:
            if name in stripped.lower():
                offenders.append(f"{pyfile.name} mentions '{name}'")
    assert not offenders, "; ".join(offenders)


def _strip_comments_and_docstrings(text: str) -> str:
    """Blank out comment and docstring spans so a substring match over the
    result only sees executable code and non-docstring string literals.

    Best-effort: if tokenization or parsing fails for any reason, the raw
    text is returned unchanged and the plain match still applies."""
    lines = list(text.splitlines(keepends=True))

    def blank(start_row, start_col, end_row, end_col):
        # 1-indexed rows, 0-indexed cols, end exclusive
        if start_row == end_row:
            line = lines[start_row - 1]
            lines[start_row - 1] = line[:start_col] + " " * (end_col - start_col) + line[end_col:]
        else:
            line = lines[start_row - 1]
            lines[start_row - 1] = line[:start_col] + " " * (len(line) - start_col)
            for r in range(start_row, end_row - 1):
                lines[r] = " " * len(lines[r])
            line = lines[end_row - 1]
            tail = min(end_col, len(line))
            lines[end_row - 1] = " " * tail + line[end_col:]

    # 1. comments (single-line tokens)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                blank(tok.start[0], tok.start[1], tok.end[0], tok.end[1])
    except (tokenize.TokenError, IndentationError):
        pass  # fall back to raw text

    # 2. docstrings (module / function / class)
    try:
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not node.body:
                    continue
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                        and isinstance(first.value.value, str):
                    blank(first.lineno, first.col_offset, first.end_lineno, first.end_col_offset)
    except SyntaxError:
        pass

    return "".join(lines)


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