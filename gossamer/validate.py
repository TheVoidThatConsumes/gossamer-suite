"""
Validates a tool's --json output against the shared Gossamer schemas.

There are two distinct envelope shapes in the suite:
  - finding-envelope.schema.json: one tool's own standalone --json output
    (top-level "tool", e.g. "pipewatch"). Emitted by tokenwatch, pipewatch,
    vsac, basemark individually.
  - aggregate-report.schema.json: the merged suite-level report emitted
    only by `gossamer audit --json` / aggregate.py (top-level "suite":
    "gossamer" + "tools_run", never a top-level "tool"). Web applies a
    minimal client-side shape guard to imported reports; the authoritative
    validator for this shape is `gossamer validate-schema --kind aggregate`.
    aggregate-report.schema.json $refs finding-envelope.schema.json's
    #/$defs/finding and #/$defs/summary rather than duplicating them, so
    both schemas must be loadable and resolvable together.

This module is meant to be called three ways:
  1. `gossamer validate-schema <file>` — manual/local check, auto-detects
     which of the two shapes the file is (see detect_schema_kind below).
  2. Directly imported in each suite tool's own CI, so schema drift is
     caught in the tool's own repo before it ever reaches `gossamer audit`
     or Web. Tool CI should call validate_report(report, kind="tool")
     explicitly rather than relying on auto-detection, since a tool's own
     CI always knows what shape it's checking.
  3. Imported by gossamer's own aggregate() path/tests to confirm
     aggregate.py's output still conforms as the schema evolves.

Resolver note: finding-envelope.schema.json's $id is an absolute GitHub
URL. A naive jsonschema setup would try to fetch that URL live over the
network to resolve aggregate-report.schema.json's $ref into it. We avoid
that with the `referencing` API (jsonschema's supported replacement for the
deprecated RefResolver): both schema files are registered locally in a
Registry under their own $ids, so every $ref resolves from memory and a
missing resource raises instead of hitting the network. This keeps
validate_report usable offline and safe to run in CI with no network
egress, consistent with the rest of the suite being offline-first.
"""

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

SCHEMA_DIR = Path(__file__).parent.parent / "schema"

TOOL_SCHEMA_FILE = "finding-envelope.schema.json"
AGGREGATE_SCHEMA_FILE = "aggregate-report.schema.json"
CATEGORIES_FILE = "categories.json"


@lru_cache(maxsize=None)
def _load_schema(filename: str) -> dict:
    schema_path = SCHEMA_DIR / filename
    if not schema_path.exists():
        raise FileNotFoundError(f"missing schema file: {schema_path}")
    return json.loads(schema_path.read_text())


@lru_cache(maxsize=None)
def category_slugs() -> frozenset[str]:
    """The controlled category vocabulary from schema/categories.json.

    This file is the extension point: a tool that needs a new slug adds it
    there (via the controller) and validation picks it up with no code
    change. An unknown slug is a hard validation error, never silently
    accepted -- a typo'd category would otherwise vanish from every
    category rollup while still counting toward the gate.
    """
    data = json.loads((SCHEMA_DIR / CATEGORIES_FILE).read_text())
    return frozenset(c["slug"] for c in data["categories"])


@lru_cache(maxsize=None)
def _registry() -> Registry:
    """Both schema files registered under their absolute $ids.

    aggregate-report.schema.json refs finding-envelope.schema.json by
    relative filename; that resolves against aggregate's own $id to exactly
    the tool schema's $id, so registering the $ids is sufficient.
    """
    resources = []
    for filename in (TOOL_SCHEMA_FILE, AGGREGATE_SCHEMA_FILE):
        schema = _load_schema(filename)
        resources.append((schema["$id"], Resource.from_contents(schema)))
    return Registry().with_resources(resources)


def _build_validator(schema: dict) -> Draft202012Validator:
    """Build a validator whose $refs resolve from the local registry."""
    # FormatChecker makes `format: date-time` actually enforceable --
    # without it jsonschema silently ignores every `format` keyword.
    return Draft202012Validator(schema, registry=_registry(), format_checker=FormatChecker())


def detect_schema_kind(report: dict) -> str:
    """Best-effort auto-detection of which shape a report is, for the CLI
    path. Returns "aggregate" or "tool". Prefers explicit, unambiguous
    signals ("suite" is const "gossamer" and only ever appears on
    aggregate reports) over absence-based guessing. Non-object JSON is
    reported as "tool" here; validate_report rejects it with a clean error
    rather than letting a `in` check raise TypeError."""
    if not isinstance(report, dict):
        return "tool"
    if "suite" in report or "tools_run" in report:
        return "aggregate"
    return "tool"


def validate_report(report: dict, kind: str | None = None) -> list[str]:
    """Return a list of human-readable error strings. Empty list = valid.

    kind: "tool" validates against finding-envelope.schema.json (a single
    tool's own --json output). "aggregate" validates against
    aggregate-report.schema.json (gossamer audit's merged output). If
    omitted, kind is auto-detected via detect_schema_kind -- callers that
    already know which shape they're checking (e.g. a tool's own CI)
    should pass kind explicitly rather than rely on detection.
    """
    if not isinstance(report, dict):
        return [f"(root): report must be a JSON object, got {type(report).__name__}"]
    if kind is None:
        kind = detect_schema_kind(report)
    if kind not in ("tool", "aggregate"):
        raise ValueError(f"unknown schema kind: {kind!r} (expected 'tool' or 'aggregate')")

    schema_file = AGGREGATE_SCHEMA_FILE if kind == "aggregate" else TOOL_SCHEMA_FILE
    schema = _load_schema(schema_file)
    validator = _build_validator(schema)

    errors = []
    for err in sorted(validator.iter_errors(report), key=lambda e: list(e.path)):
        path = " -> ".join(str(p) for p in err.path) or "(root)"
        errors.append(f"{path}: {err.message}")

    # The schema only constrains the category's lexical shape; membership
    # in the shared taxonomy is enforced here (see category_slugs).
    known = category_slugs()
    findings = report.get("findings")
    if isinstance(findings, list):
        for i, finding in enumerate(findings):
            if not isinstance(finding, dict):
                continue  # the schema error above already covers this
            category = finding.get("category")
            if isinstance(category, str) and category not in known:
                errors.append(
                    f"findings -> {i} -> category: unknown category {category!r} "
                    f"(not in schema/{CATEGORIES_FILE})"
                )
    return errors


def validate_file(path: str, kind: str | None = None) -> list[str]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return [f"file not found: {path}"]
    except IsADirectoryError:
        return [f"not a file: {path}"]
    except PermissionError:
        return [f"cannot read file (permission denied): {path}"]
    except UnicodeDecodeError:
        return [f"file is not UTF-8 text: {path}"]
    except OSError as e:
        return [f"cannot read file: {e}"]

    try:
        report = json.loads(text)
    except json.JSONDecodeError as e:
        return [f"not valid JSON: {e}"]
    except RecursionError:
        return [f"not valid JSON: nesting is too deep to parse: {path}"]
    return validate_report(report, kind=kind)