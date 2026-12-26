#!/usr/bin/env python3
"""Baseline record/check for IAM policy documents (Basemark, BM-I3).

Records the canonical hash (spec v1.0) of policy files and detects drift
against a stored baseline. Zero dependencies; the canonicalizer is
iamjson_canonical.py in this directory.

    python specs/reference/baseline.py record --baseline iam-baseline.json policies/*.json
    python specs/reference/baseline.py check  --baseline iam-baseline.json policies/*.json

Exit codes: 0 clean, 1 drift (check only), 2 usage/input error. Paths are
recorded exactly as given on the command line, so pass the same spellings to
both commands (relative to the same working directory).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import iamjson_canonical as canon

FORMAT_VERSION = 1
SPEC_VERSION = "1.0"


class BaselineError(Exception):
    pass


def _strip_field(value, dotted):
    """Remove a dotted path (dict keys only) from a parsed policy."""
    parts = dotted.split(".")
    if not all(parts):
        raise BaselineError(f"invalid --strip-field: {dotted!r}")
    if len(parts) == 1:
        if isinstance(value, dict):
            value.pop(parts[0], None)
        return value
    child = value.get(parts[0]) if isinstance(value, dict) else None
    if isinstance(child, (dict, list)):
        _strip_field(child, ".".join(parts[1:]))
    return value


def _hash_file(path: Path, strip_fields):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BaselineError(f"{path}: cannot read: {exc}") from exc
    try:
        value = canon.parse(text)
    except canon.CanonicalizationError as exc:
        raise BaselineError(f"{path}: {exc}") from exc
    for dotted in strip_fields:
        _strip_field(value, dotted)
    return canon.canonical_hash(value)


def build_entries(paths, strip_fields):
    entries = {}
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise BaselineError(f"{raw}: not a regular file")
        key = path.as_posix()
        if key in entries:
            raise BaselineError(f"{raw}: duplicate path")
        entries[key] = {"sha256": _hash_file(path, strip_fields),
                        "spec_version": SPEC_VERSION}
    return dict(sorted(entries.items()))


def load_baseline(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError(f"{path}: cannot read baseline: {exc}") from exc
    if not isinstance(data, dict) or data.get("format_version") != FORMAT_VERSION:
        raise BaselineError(f"{path}: unsupported baseline format")
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise BaselineError(f"{path}: baseline has no entries object")
    for name, entry in entries.items():
        if (not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str)
                or len(entry["sha256"]) != 64
                or set(entry["sha256"]) - set("0123456789abcdef")):
            raise BaselineError(f"{path}: malformed entry for {name!r}")
        if entry.get("spec_version") != SPEC_VERSION:
            raise BaselineError(
                f"{path}: {name!r} was recorded with spec version "
                f"{entry.get('spec_version')!r}, current is {SPEC_VERSION!r}")
    return entries


def cmd_record(args):
    entries = build_entries(args.files, args.strip_field)
    document = {"format_version": FORMAT_VERSION, "spec_version": SPEC_VERSION,
                "entries": entries}
    Path(args.baseline).write_text(json.dumps(document, indent=2) + "\n",
                                   encoding="utf-8")
    print(f"recorded {len(entries)} policy file(s) in {args.baseline}")
    return 0


def cmd_check(args):
    recorded = load_baseline(Path(args.baseline))
    current = build_entries(args.files, args.strip_field)
    drift = []
    for name in sorted(set(recorded) | set(current)):
        old, new = recorded.get(name), current.get(name)
        if old is None:
            drift.append(("added", name))
        elif new is None:
            drift.append(("removed", name))
        elif old["sha256"] != new["sha256"]:
            drift.append(("changed", name))
    if not drift:
        print(f"clean: {len(current)} policy file(s) match {args.baseline}")
        return 0
    for kind, name in drift:
        print(f"DRIFT {kind}: {name}", file=sys.stderr)
    print(f"drift detected in {len(drift)} file(s)", file=sys.stderr)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (
            ("record", cmd_record, "write a baseline for the given policy files"),
            ("check", cmd_check, "compare policy files against a stored baseline")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("--baseline", required=True, help="baseline JSON path")
        cmd.add_argument("--strip-field", action="append", default=[],
                         metavar="DOTTED",
                         help="remove this dotted field before hashing (repeatable)")
        cmd.add_argument("files", nargs="+", help="IAM policy JSON files")
        cmd.set_defaults(func=func)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BaselineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
