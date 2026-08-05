import argparse
import json
import subprocess
import sys

from .aggregate import aggregate, gate_passed, SEVERITIES
from .registry import REGISTRY, installed_tools, missing_tools
from .validate import validate_file


def cmd_audit(args) -> int:
    report = aggregate(repo=args.repo)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_human(report)

    if report["tools_missing"] and not args.quiet:
        names = ", ".join(t.name for t in [REGISTRY[n] for n in report["tools_missing"]])
        print(f"\nnote: {names} not installed -- run `gossamer status` for setup", file=sys.stderr)

    if args.gate:
        return 0 if gate_passed(report, args.gate) else 1
    return 0


def cmd_status(args) -> int:
    present = installed_tools()
    missing = missing_tools()
    print("Gossamer suite status\n")
    for spec in present:
        print(f"  [x] {spec.name:<12} installed")
    for spec in missing:
        print(f"  [ ] {spec.name:<12} not installed  ->  pip install gossamer[{spec.name}]")
    if not present:
        print("\nNo suite tools installed. Try: pip install gossamer[full]")
    return 0


def cmd_validate_schema(args) -> int:
    errors = validate_file(args.file)
    if not errors:
        print(f"valid: {args.file} conforms to the finding-envelope schema")
        return 0
    print(f"invalid: {args.file}\n")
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
        print(f"{spec.name} is not installed -- pip install gossamer[{spec.name}]", file=sys.stderr)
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


def main() -> int:
    # Passthrough tools (tokenwatch, pipewatch, ...) are dispatched before
    # argparse ever sees them, since their own flags shouldn't have to be
    # known to gossamer's parser.
    if len(sys.argv) > 1 and sys.argv[1] in REGISTRY:
        return cmd_passthrough(sys.argv[1], sys.argv[2:])

    parser = argparse.ArgumentParser(prog="gossamer", description="Unified CLI for the Gossamer supply chain security suite")
    sub = parser.add_subparsers(dest="command")

    p_audit = sub.add_parser("audit", help="run all installed suite tools and aggregate findings")
    p_audit.add_argument("--repo", default=".", help="path to repo (default: current dir)")
    p_audit.add_argument("--json", action="store_true", help="emit merged JSON report envelope")
    p_audit.add_argument("--gate", choices=SEVERITIES, default=None,
                          help="exit non-zero if any finding at/above this severity exists")
    p_audit.add_argument("--quiet", action="store_true", help="suppress missing-tool notices")
    p_audit.set_defaults(func=cmd_audit)

    p_status = sub.add_parser("status", help="show which suite tools are installed")
    p_status.set_defaults(func=cmd_status)

    p_val = sub.add_parser("validate-schema", help="validate a --json report against the shared finding schema")
    p_val.add_argument("file", help="path to a JSON report file")
    p_val.set_defaults(func=cmd_validate_schema)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())