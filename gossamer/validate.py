"""
Validates a tool's --json output against the shared finding-envelope schema.

This is meant to be called two ways:
  1. `gossamer validate-schema <file>` — manual/local check.
  2. Directly imported in each suite tool's own CI, so schema drift is caught
     in the tool's own repo before it ever reaches `gossamer audit` or Web.
"""

import json
from importlib import resources
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError


def _load_schema() -> dict:
    schema_path = Path(__file__).parent.parent / "schema" / "finding-envelope.schema.json"
    return json.loads(schema_path.read_text())


def validate_report(report: dict) -> list[str]:
    """Return a list of human-readable error strings. Empty list = valid."""
    schema = _load_schema()
    validator = Draft202012Validator(schema)
    errors = []
    for err in sorted(validator.iter_errors(report), key=lambda e: list(e.path)):
        path = " -> ".join(str(p) for p in err.path) or "(root)"
        errors.append(f"{path}: {err.message}")
    return errors


def validate_file(path: str) -> list[str]:
    try:
        report = json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        return [f"not valid JSON: {e}"]
    except FileNotFoundError:
        return [f"file not found: {path}"]
    return validate_report(report)