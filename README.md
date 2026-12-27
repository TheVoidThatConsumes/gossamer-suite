<p align="center">
  <img src="packages/gossamer-web/gossamer_web/assets/static/icons/gossamer-tree.png" alt="Gossamer Suite tree, web, and spider logo" width="260">
</p>

# <h1 align="center">GOSSAMER SUITE</h1>

Lightweight, composable supply-chain security tools sharing one JSON finding schema and CLI.

| | |
|---|---|
| **Status** | Early (Six suite members live, existing core CLI/schema/aggregate/validation) |
| **License** | Apache 2.0 (code) · CC BY 4.0 (documentation) |
| **Language** | Python 3.12+ |
| **Maintainer** | David Obi ([@TheVoidThatConsumes](https://github.com/TheVoidThatConsumes)) |

## Suite members

| Tool | Status | Package | Function |
|---|---|---|---|
| [tokenwatch](https://github.com/TheVoidThatConsumes/tokenwatch) | Live | `tokenwatch-cli` | Git history scanning for committed secrets |
| [pipewatch](https://github.com/TheVoidThatConsumes/pipewatch) | Live | `pipewatch-cli` | CI/CD pipeline integrity monitoring |
| [Basemark](https://github.com/TheVoidThatConsumes/basemark) | Live (0.1.0) | `basemark` | Configuration drift detection (IAM JSON, Dockerfile, Kubernetes, nginx) |
| [VSac](https://github.com/TheVoidThatConsumes/vsac) | Live (alpha) | `vsac` | Dependency CVE scanning, slopsquatting detection, SBOM export |
| [wyrm](https://github.com/TheVoidThatConsumes/wyrmwood) | Live | `wyrmwood` | Wireless edge intrusion detection (host-dependent; excluded from `gossamer audit`, run via `gossamer wyrm ...`) |
| [gossamer-threat-feed](https://github.com/TheVoidThatConsumes/gossamer-threat-feed) | Live (0.1.1) | `gossamer-threat-feed` | Signed, offline-consumable threat intelligence snapshots |
| [Web](https://github.com/TheVoidThatConsumes/gossamer-suite/tree/main/packages/gossamer-web) | Live | `gossamer-web-ui` | Unified findings dashboard — assets-only package, consumed by the suite and by Ocelli |

Each tool is maintained in its own repository with independent versioning. This repository is the integration point: the CLI, the shared schema, and Web (published as the assets-only `gossamer-web-ui` package).

## Installation

```bash
pip install tokenwatch-cli
pip install pipewatch-cli
pip install vsac
pip install basemark
pip install gossamer-suite[tokenwatch,pipewatch,vsac,basemark]

# The Web dashboard assets, separately (no suite CLI or tools pulled in)
pip install gossamer-web-ui     # or: pip install ./packages/gossamer-web
```

`gossamer-suite` is the PyPI package name and installs the `gossamer` command.

wyrm is host-dependent and excluded from `gossamer audit`; install the `wyrmwood` distribution (it provides the `wyrm` command) from its own repository and use the `gossamer wyrm ...` passthrough. Never `pip install wyrm`: that PyPI name is an unrelated project.

**Requirements:** Python 3.12+ for the meta-package and pipewatch; tokenwatch 3.9+, vsac 3.10+, basemark 3.10+. `git` on `PATH` (tokenwatch), `pyyaml` (pipewatch, basemark).

## Usage

```bash
gossamer status                    # list installed suite members
gossamer --version                 # CLI/suite version
gossamer audit                     # run every installed tool, merge findings (advisory)
gossamer audit --json              # emit one merged JSON report envelope
gossamer audit --gate CRITICAL     # exit non-zero on CRITICAL findings, non-scored findings, or tool errors
gossamer audit --gate HIGH --require-tools   # also fail if no tool actually ran
gossamer tokenwatch --history      # pass arguments through to an individual tool
gossamer wyrm --help               # wyrm is passthrough-only (not part of repo audits)
```

Without `--gate`, `gossamer audit` is advisory for findings (exit 0); tool errors still exit 1. `--allow-tool-errors` is the explicit opt-out for the gate's error check.

CI gate pattern:

```bash
gossamer audit --gate HIGH --json | jq -e '.summary.CRITICAL == 0 and (.summary.non_scored_count // 0) == 0'
```

`--gate` fails closed: any `non_scored` finding fails the gate at any threshold. A tool that isn't installed is skipped, not treated as an error.

Accepted findings from tokenwatch's `tw.bsl` stay visible but never gate; the baseline accepts exact fingerprints only, with a reason and expiry date.

## Finding schema

Every tool emits findings in one shape:

```json
{
  "schema_version": "1.0",
  "tool": "pipewatch",
  "timestamp": "2026-08-04T08:00:00Z",
  "repo": "...",
  "findings": [
    {
      "id": "PW-INJ-001",
      "severity": "CRITICAL",
      "category": "pull-request-target",
      "title": "pull_request_target checks out PR head with write permissions",
      "location": "ci.yml:14"
    }
  ],
  "summary": { "total": 1, "CRITICAL": 1, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0 }
}
```

Each tool validates its `--json` output against this schema in CI. `non_scored: true` marks a placeholder/coverage finding that fails `gossamer audit --gate` regardless of threshold. `accepted: true` marks a reviewed `tw.bsl` finding kept visible at `INFO` and excluded from gate counts.

Member repos keep a copy of the schema for contract tests. Set `GOSSAMER_SCHEMA_DIR` to a directory containing `finding-envelope.schema.json` and `categories.json`, or refresh a vendored copy with `gossamer export-schema --dest <dir>`.

## Architecture

Every suite member is fully offline in the integrated scan path. **ONLY ONE OPTIONAL** integration point (VSac's digest mode, which consumes a signed snapshot from `gossamer-threat-feed`) touches the public internet, and only when explicitly enabled. `gossamer-threat-feed` itself stands alone and requires no Gossamer installation to publish or be consumed, and nothing in this suite requires it to exist.

```
tokenwatch · pipewatch · Basemark · VSac (local)     — fully offline, always
VSac --digest, Web (backended)                   — optional, verified pull from
                                                    gossamer-threat-feed
```

## Versioning

Every suite member versions independently. This repository's `pyproject.toml` pins compatible ranges per tool.

## License

- **Code**: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- **Documentation**: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
