import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .aggregate import aggregate, gate_passed, SEVERITIES, DEFAULT_TIMEOUT
from .registry import REGISTRY, installed_tools, missing_tools
from .validate import validate_file, detect_schema_kind, SCHEMA_DIR
from . import __version__


def cmd_audit(args) -> int:
    # Fail loudly on a bad --repo path instead of letting subprocess raise
    # FileNotFoundError inside run_tool, which would misreport every tool
    # as "not installed".
    if not os.path.isdir(args.repo):
        print(f"error: repo not found: {args.repo}", file=sys.stderr)
        return 2
    # A directory can exist yet be unreadable/unsearchable; subprocess would
    # then raise PermissionError from inside the audit.
    if not os.access(args.repo, os.R_OK | os.X_OK):
        print(f"error: repo is not readable: {args.repo}", file=sys.stderr)
        return 2
    report = aggregate(repo=args.repo, timeout=args.timeout)

    if args.json:
        try:
            # allow_nan=False: NaN/Infinity are not JSON, and emitting them
            # would make the report unparseable for strict consumers (the
            # Web dashboard's JSON.parse) even though Python accepts them.
            text = json.dumps(report, indent=2, allow_nan=False)
        except ValueError as exc:
            print(f"error: refusing to emit a non-JSON report: {exc}", file=sys.stderr)
            return 2
        print(text)
    else:
        _print_human(report)

    if report["tools_missing"] and not args.quiet:
        names = ", ".join(t.name for t in [REGISTRY[n] for n in report["tools_missing"]])
        print(f"\nnote: {names} not installed -- run `gossamer status` for setup", file=sys.stderr)

    if args.gate:
        return 0 if gate_passed(
            report, args.gate,
            allow_tool_errors=args.allow_tool_errors,
            require_tools=args.require_tools,
        ) else 1
    # Without --gate the audit is advisory for findings, but a run that
    # couldn't execute its tools is still a failure, not a clean result.
    if args.require_tools and not report["tools_run"]:
        print("error: no suite tools ran (--require-tools)", file=sys.stderr)
        return 1
    if report["errors"]:
        return 1
    return 0


def cmd_status(args) -> int:
    present = installed_tools()
    missing = missing_tools()
    print("Gossamer suite status\n")
    for spec in present:
        print(f"  [x] {spec.name:<12} installed")
    for spec in missing:
        print(f"  [ ] {spec.name:<12} not installed  ->  pip install gossamer-suite[{spec.name}]")
    if not present:
        print("\nNo suite tools installed. Try: pip install gossamer-suite[full]")
    return 0


def cmd_validate_schema(args) -> int:
    # kind=None means auto-detect (aggregate vs. single-tool envelope) --
    # explicit --kind is for CI callers that already know which shape
    # they're checking and don't want to rely on detection.
    kind = args.kind
    errors = validate_file(args.file, kind=kind)

    if kind is None:
        # Report which shape was actually validated against, since
        # auto-detection is invisible otherwise and that's exactly the
        # kind of silent mismatch that caused the Web/aggregate bug.
        try:
            report = json.loads(Path(args.file).read_text())
            kind = detect_schema_kind(report)
        except Exception:
            kind = "tool"  # fall back to whatever validate_file already tried

    schema_label = "aggregate-report" if kind == "aggregate" else "finding-envelope"

    if not errors:
        print(f"valid: {args.file} conforms to the {schema_label} schema")
        return 0
    print(f"invalid: {args.file} (checked against {schema_label} schema)\n")
    for e in errors:
        print(f"  - {e}")
    return 1


def cmd_passthrough(tool_name: str, extra_args: list) -> int:
    spec = REGISTRY.get(tool_name)
    if spec is None:
        print(f"unknown tool: {tool_name}", file=sys.stderr)
        return 2
    try:
        proc = subprocess.run([spec.command, *extra_args])
        return proc.returncode
    except FileNotFoundError:
        print(f"{spec.name} is not installed -- pip install gossamer-suite[{spec.name}]", file=sys.stderr)
        return 127


def _print_human(report: dict) -> None:
    s = report["summary"]
    print(f"gossamer audit -- {report['repo']}  ({', '.join(report['tools_run']) or 'no tools run'})\n")
    if not report["findings"]:
        print("  no findings")
    for f in report["findings"]:
        print(f"  [{f.get('severity', '?'):<8}] {f.get('id', '?'):<10} {f.get('title', '')}")
    print(
        f"\n  total {s['total']}  "
        f"critical {s['CRITICAL']}  high {s['HIGH']}  medium {s['MEDIUM']}  "
        f"low {s['LOW']}  info {s['INFO']}"
    )
    for e in report["errors"]:
        print(f"  ! {e['tool']} failed: {e['reason']}", file=sys.stderr)
    for w in report.get("warnings", []):
        print(f"  ! {w}", file=sys.stderr)


def cmd_feed(args) -> int:
    '''Delegate to the gossamer-threat-feed producer if installed.'''
    import shutil
    import subprocess
    binary = shutil.which("gossamer-feed")
    if binary is None:
        print("gossamer-threat-feed is not installed -- "
              "pip install gossamer-suite[feed] (or gossamer-threat-feed)", file=sys.stderr)
        return 127
    try:
        proc = subprocess.run([binary, *args.feed_args])
        return proc.returncode
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"could not run gossamer-feed: {exc}", file=sys.stderr)
        return 1


def cmd_export_schema(args) -> int:
    """Copy the canonical schemas for member repos' contract tests.

    Member test suites keep a vendored copy so they stay hermetic; this is
    the one command that refreshes it from the source of truth. Their tests
    also honor GOSSAMER_SCHEMA_DIR to use a checkout instead of the copy.
    """
    dest = Path(args.dest)
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create {dest}: {exc}", file=sys.stderr)
        return 2
    for name in ("finding-envelope.schema.json", "aggregate-report.schema.json",
                 "categories.json"):
        source = SCHEMA_DIR / name
        try:
            (dest / name).write_bytes(source.read_bytes())
        except OSError as exc:
            print(f"error: cannot export {name}: {exc}", file=sys.stderr)
            return 2
        print(f"exported {name}")
    return 0


def main() -> int:
    # Passthrough tools (tokenwatch, pipewatch, ...) are dispatched before
    # argparse ever sees them, since their own flags shouldn't have to be
    # known to gossamer's parser.
    if len(sys.argv) > 1 and sys.argv[1] in REGISTRY:
        return cmd_passthrough(sys.argv[1], sys.argv[2:])

    parser = argparse.ArgumentParser(prog="gossamer", description="Unified CLI for the Gossamer supply chain security suite")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_audit = sub.add_parser("audit", help="run all installed suite tools and aggregate findings")
    p_audit.add_argument("--repo", default=".", help="path to repo (default: current dir)")
    p_audit.add_argument("--json", action="store_true", help="emit merged JSON report envelope")
    p_audit.add_argument("--gate", choices=SEVERITIES, default=None,
                          help="exit non-zero if any finding at/above this severity exists, "
                               "or if any tool errored (see --allow-tool-errors)")
    p_audit.add_argument("--allow-tool-errors", action="store_true",
                          help="let --gate pass even when a tool crashed, timed out, or "
                               "emitted an invalid envelope (default: errors block the gate)")
    p_audit.add_argument("--require-tools", action="store_true",
                          help="fail when no suite tools ran -- an empty audit is not a clean audit")
    p_audit.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                          help=f"per-tool timeout in seconds (default: {DEFAULT_TIMEOUT})")
    p_audit.add_argument("--quiet", action="store_true", help="suppress missing-tool notices")
    p_audit.set_defaults(func=cmd_audit)

    p_status = sub.add_parser("status", help="show which suite tools are installed")
    p_status.set_defaults(func=cmd_status)

    p_val = sub.add_parser("validate-schema", help="validate a --json report against a shared Gossamer schema")
    p_val.add_argument("file", help="path to a JSON report file")
    p_val.add_argument(
        "--kind", choices=["tool", "aggregate"], default=None,
        help="which schema to validate against: 'tool' for a single suite tool's own "
             "--json output (finding-envelope.schema.json), 'aggregate' for `gossamer "
             "audit --json` output (aggregate-report.schema.json). Default: auto-detect."
    )
    p_val.set_defaults(func=cmd_validate_schema)

    p_exp = sub.add_parser(
        "export-schema",
        help="copy the canonical schemas into a directory (member-repo contract tests)")
    p_exp.add_argument("--dest", required=True, metavar="DIR",
                       help="destination directory (created if missing)")
    p_exp.set_defaults(func=cmd_export_schema)

    p_feed = sub.add_parser("feed", help="delegate to the gossamer-threat-feed producer (if installed)")
    p_feed.add_argument("feed_args", nargs=argparse.REMAINDER, help="arguments passed to gossamer-feed")
    p_feed.set_defaults(func=cmd_feed)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())