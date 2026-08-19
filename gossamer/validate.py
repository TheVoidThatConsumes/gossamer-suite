"""
Validates a tool's --json output against the shared Gossamer schemas.

There are two distinct envelope shapes in the suite:
  - finding-envelope.schema.json: one tool's own standalone --json output
    (top-level "tool", e.g. "pipewatch"). Emitted by tokenwatch, pipewatch,
    vsac, molt individually.
  - aggregate-report.schema.json: the merged suite-level report emitted
    only by `gossamer audit --json` / aggregate.py (top-level "suite":
    "gossamer" + "tools_run", never a top-level "tool"). This is what Web
    (dashboard.html) validates incoming reports against.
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
URL. A default jsonschema RefResolver will try to fetch that URL live over
the network to resolve aggregate-report.schema.json's $ref into it. We
avoid that here by registering the local copy under its own $id with the
resolver instead of letting it resolve over HTTP -- this keeps
validate_report usable offline and safe to run in CI with no network
egress, consistent with the rest of the suite being offline-first.
"""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, RefResolver
from jsonschema.exceptions import ValidationError

SCHEMA_DIR = Path(__file__).parent.parent / "schema"

TOOL_SCHEMA_FILE = "finding-envelope.schema.json"
AGGREGATE_SCHEMA_FILE = "aggregate-report.schema.json"


def _load_schema(filename: str) -> dict:
    schema_path = SCHEMA_DIR / filename
    if not schema_path.exists():
        raise FileNotFoundError(f"missing schema file: {schema_path}")
    return json.loads(schema_path.read_text())


def _build_validator(schema: dict) -> Draft202012Validator:
    """Build a validator with both schema files registered locally, so any
    $ref between them (aggregate-report.schema.json -> finding-envelope's
    $defs) resolves from disk instead of attempting a live fetch of the
    absolute GitHub $id URL."""
    tool_schema = _load_schema(TOOL_SCHEMA_FILE)
    aggregate_schema = _load_schema(AGGREGATE_SCHEMA_FILE)

    store = {
        tool_schema["$id"]: tool_schema,
        # aggregate-report.schema.json refs the tool schema by relative
        # filename ("finding-envelope.schema.json#/$defs/..."), not by its
        # absolute $id, so register that resolvable form too.
        TOOL_SCHEMA_FILE: tool_schema,
        aggregate_schema["$id"]: aggregate_schema,
        AGGREGATE_SCHEMA_FILE: aggregate_schema,
    }
    resolver = RefResolver.from_schema(schema, store=store)
    # FormatChecker makes `format: date-time` actually enforceable --
    # without it jsonschema silently ignores every `format` keyword.
    return Draft202012Validator(schema, resolver=resolver, format_checker=FormatChecker())


def detect_schema_kind(report: dict) -> str:
    """Best-effort auto-detection of which shape a report is, for the CLI
    path. Returns "aggregate" or "tool". Prefers explicit, unambiguous
    signals ("suite" is const "gossamer" and only ever appears on
    aggregate reports) over absence-based guessing."""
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
    return errors


def validate_file(path: str, kind: str | None = None) -> list[str]:
    try:
        report = json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        return [f"not valid JSON: {e}"]
    except FileNotFoundError:
        return [f"file not found: {path}"]
    return validate_report(report, kind=kind)