<p align="center">
  <img src="packages/gossamer-web/gossamer_web/assets/static/icons/gossamer-tree.png" alt="Gossamer Suite tree, web, and spider logo" width="260">
</p>

# <h1 align="center">GOSSAMER SUITE</h1>

A collection of lightweight & composable supply chain security tools sharing a unified JSON schema and CLI.

| | |
|---|---|
| **Status** | Early (Six suite members live, existing core CLI/schema/aggregate/validation) |
| **License** | Apache 2.0 (code) · CC BY 4.0 (documentation) |
| **Language** | Python 3.12+ |
| **Maintainer** | David Obi ([@TheVoidThatConsumes](https://github.com/TheVoidThatConsumes)) |

---

## Table of contents

1. [Overview](#overview)
2. [Suite members](#suite-members)
3. [Installation](#installation)
4. [Usage](#usage)
5. [Finding schema](#finding-schema)
6. [Architecture](#architecture)
7. [Versioning](#versioning)
8. [Repository structure](#repository-structure)
9. [Status and roadmap](#status-and-roadmap)
10. [License](#license)

---

## Overview

Supply chain attacks exploit the gap between what a team believes is happening in its codebase and pipelines, and what's actually happening: undisclosed vulnerabilities in dependencies, secrets committed and forgotten, pipelines modified without review, configuration drifting from its intended state.

Gossamer Suite is a set of narrowly scoped tools, each covering one layer of that problem, each independently installable and useful standalone, all emitting one shared JSON finding schema so they compose cleanly through a single CLI when used together.

**Design principles**

| Principle | Description |
|---|---|
| Single-file distribution | Each tool is droppable into any repository without installation, where its scope allows it |
| Stdlib-first | External dependencies kept to the minimum required |
| Exit-code driven | Each tool exits non-zero on its own findings; `gossamer audit --gate` exits non-zero on findings at/above the threshold, non-scored findings, or tool errors |
| Structured output | One consistent JSON schema across every tool |
| Independent by default | No suite member requires another to function |

---

## Suite members

| Tool | Status | Package | Function |
|---|---|---|---|
| [tokenwatch](https://github.com/TheVoidThatConsumes/tokenwatch) | Live | `tokenwatch-cli` | Git history scanning for committed secrets |
| [pipewatch](https://github.com/TheVoidThatConsumes/pipewatch) | Live | `pipewatch-cli` | CI/CD pipeline integrity monitoring |
| [Basemark](https://github.com/TheVoidThatConsumes/basemark) | Live (0.1.0) | `basemark` | Configuration drift detection (IAM JSON, Dockerfile, Kubernetes, nginx) |
| [VSac](https://github.com/TheVoidThatConsumes/vsac) | Live (alpha) | `vsac` | Dependency CVE scanning, slopsquatting detection, SBOM export |
| wyrm | Live | `wyrmwood` | Wireless edge intrusion detection (host-dependent; excluded from `gossamer audit`, run via `gossamer wyrm ...`) |
| [gossamer-threat-feed](https://github.com/TheVoidThatConsumes/gossamer-threat-feed) | Live (0.1.1) | `gossamer-threat-feed` | Signed, offline-consumable threat intelligence snapshot |
| Web | Phases 1–2 done | `gossamer-web-ui` | Unified findings dashboard — assets-only package, consumed by the suite and by Ocelli |

Each tool is maintained in its own repository with independent versioning. This repository is the integration point: the CLI, the shared schema, and Web
(published as the assets-only `gossamer-web-ui` package).

---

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

`gossamer-suite` is the PyPI package name; it installs the `gossamer` command.

wyrm is host-dependent and excluded from `gossamer audit`; install the `wyrmwood` distribution (it provides the `wyrm` command) from its own repository and use the `gossamer wyrm ...` passthrough. Never `pip install wyrm`: that PyPI name is an unrelated project.

**Requirements:** Python 3.12+ for the meta-package and pipewatch; tokenwatch 3.9+, vsac 3.10+, basemark 3.10+. `git` on `PATH` (tokenwatch), `pyyaml` (pipewatch, basemark).

---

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

Without `--gate`, `gossamer audit` is advisory for findings (exit 0); tool
errors still exit 1. `--allow-tool-errors` is the explicit opt-out for the
gate's error check.

CI gate pattern (checking the fail-closed gate yourself, e.g. without relying on the exit code):

```bash
gossamer audit --gate HIGH --json | jq -e '.summary.CRITICAL == 0 and (.summary.non_scored_count // 0) == 0'
```

`--gate` itself already fails closed: any `non_scored` finding (coverage gap, declined manifest — a scope that was never meaningfully evaluated) fails the gate at any threshold.

A tool that isn't installed is skipped, not treated as an error — `gossamer audit` runs against whatever subset of the suite is present.

Accepted findings from tokenwatch's `tw.bsl` stay visible in the report but never gate (they are excluded from the aggregate severity counts; see `DECISIONS.md`). The baseline accepts exact fingerprints only, with a reason and an expiry date.

---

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

| Field | Type | Description |
|---|---|---|
| `id` | string | Unique identifier, tool-prefixed (`PW-`, `TW-`, `VS-`, `BM-`) |
| `severity` | string | `CRITICAL` \| `HIGH` \| `MEDIUM` \| `LOW` \| `INFO` |
| `category` | string | Machine-readable slug, drawn from a shared taxonomy |
| `location` | string | File, line, or step reference |
| `non_scored` | bool | Optional. True when the severity is a schema-required placeholder rather than a real risk assessment (e.g. nothing was evaluated for this finding's scope). Fail-closed: any non-scored finding fails `gossamer audit --gate` regardless of threshold |
| `accepted` | bool | Optional. True when a reviewed findings baseline (`tw.bsl`) accepted this exact finding. Accepted findings stay visible at `INFO` but are excluded from the aggregate gate's severity counts, so they never gate; they cannot accept a coverage gap (see `DECISIONS.md`) |

Each tool validates its own `--json` output against this schema in CI, so drift is caught before it reaches `gossamer audit` or Web.

Member repos keep a hermetic copy of the schema for their contract tests. To use this checkout (or an installed suite) instead, set `GOSSAMER_SCHEMA_DIR` to a directory containing `finding-envelope.schema.json` and `categories.json` (pipewatch and VSac honor it). Refresh a vendored copy with `gossamer export-schema --dest <dir>`; the copies are drift-tested against this repository when it is present.

---

## Architecture

Every suite member is fully offline in the integrated scan path — `gossamer audit` never passes a network-using flag (pipewatch's standalone `pin-audit --verify-shas`, an opt-in GitHub API check, is never invoked by the suite). Exactly one optional integration point — VSac's digest mode, consuming a signed snapshot from `gossamer-threat-feed` — touches the public internet, and only when explicitly enabled. `gossamer-threat-feed` itself stands alone: it requires no Gossamer installation to publish or be consumed, and nothing in this suite requires it to exist.

```
tokenwatch · pipewatch · Basemark · VSac (local)     — fully offline, always
VSac --digest, Web (backended)                   — optional, verified pull from
                                                    gossamer-threat-feed
```

---

## Versioning

Every suite member versions independently. This repository's `pyproject.toml` pins compatible ranges per tool; a tool's breaking change is a pin update here, not a coordinated suite release.

Report envelopes carry `schema_version: "1.0"`. Additive optional changes stay at 1.0; breaking changes bump it and require lockstep producer/consumer updates (see `DECISIONS.md`).

Release steps (member tool releases, extras bumps, baseline refreshes, required credentials): see `RELEASING.md`.

---

## Repository structure

```
TheVoidThatConsumes/
├── tokenwatch/             independent repo, own CI and releases
├── pipewatch/              independent repo, own CI and releases
├── basemark/                   independent repo, own CI and releases
├── vsac/                   independent repo, own CI and releases
├── wyrmwood/               independent repo, own CI and releases
├── gossamer-threat-feed/   independent repo, own release cadence
└── gossamer-suite/         this repository — CLI, schema, Web
```

---

## Status and roadmap

| Tool | Status | Next milestone |
|---|---|---|
| tokenwatch | Live (0.9.0) | Suite branding pass |
| pipewatch | Live (0.9.0) | — |
| gossamer-suite (this repo) | Core CLI/schema/aggregate/validation done | Suite branding pass |
| Basemark | Live (0.1.0) | Namespaced signing for tokenwatch/pipewatch baselines; field-level drift attribution |
| VSac | Live (0.5.1) | Digest tier (KEV/OSSF correlation), then license compliance |
| wyrm | Live (0.6.0) | Re-validate against each signed wyrm release; categories are published |
| gossamer-threat-feed | Live (0.1.1) | Signing pipeline and key distribution |
| Web | Phases 1–2 done | Backended mode via `gossamer-threat-feed` |

---

## License

- **Code**: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- **Documentation**: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
