<p align="center">
  <img src="packages/gossamer-web/gossamer_web/assets/static/icons/gossamer-tree.png" alt="Gossamer Suite tree, web, and spider logo" width="260">
</p>

# Gossamer Suite

A collection of lightweight & composable supply chain security tools sharing a unified JSON schema and CLI.

| | |
|---|---|
| **Status** | Early — three suite members live, core CLI/schema/aggregate/validation in place |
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
| Exit-code driven | Every command exits non-zero on findings, for CI/CD gating |
| Structured output | One consistent JSON schema across every tool |
| Independent by default | No suite member requires another to function |

---

## Suite members

| Tool | Status | Package | Function |
|---|---|---|---|
| [tokenwatch](https://github.com/TheVoidThatConsumes/tokenwatch) | Live | `tokenwatch-cli` | Git history scanning for committed secrets |
| [pipewatch](https://github.com/TheVoidThatConsumes/pipewatch) | Live | `pipewatch-cli` | CI/CD pipeline integrity monitoring |
| Molt | Design phase | `molt-cli` | Configuration drift detection (canonicalization specs first: IAM JSON → Dockerfile → Kubernetes → nginx) |
| [VSac](https://github.com/TheVoidThatConsumes/vsac) | Live (alpha) | `vsac` | Dependency CVE scanning, slopsquatting detection, SBOM export |
| [gossamer-threat-feed](https://github.com/TheVoidThatConsumes/gossamer-threat-feed) | Unstarted | — | Signed, offline-consumable threat intelligence snapshot |
| Web | Phases 1–2 done | `gossamer-web` | Unified findings dashboard — assets-only package, consumed by the suite and by Ocelli |

Each tool is maintained in its own repository with independent versioning. This repository is the integration point: the CLI, the shared schema, and Web
(published as the assets-only `gossamer-web` package).

---

## Installation

```bash
pip install tokenwatch-cli
pip install pipewatch-cli
pip install vsac
pip install gossamer-suite[tokenwatch,pipewatch,vsac]

# The Web dashboard assets, separately (no suite CLI or tools pulled in)
pip install gossamer-web        # or: pip install ./packages/gossamer-web
```

`gossamer-suite` is the PyPI package name; it installs the `gossamer` command.

**Requirements:** Python 3.12+ for the meta-package and pipewatch; tokenwatch 3.9+, vsac 3.10+. `git` on `PATH` (tokenwatch), `pyyaml` (pipewatch).

---

## Usage

```bash
gossamer status                    # list installed suite members
gossamer audit                     # run every installed tool, merge findings
gossamer audit --json              # emit one merged JSON report envelope
gossamer audit --gate CRITICAL     # exit non-zero if any CRITICAL finding exists
gossamer tokenwatch --history      # pass arguments through to an individual tool
```

CI gate pattern (checking the fail-closed gate yourself, e.g. without relying on the exit code):

```bash
gossamer audit --gate HIGH --json | jq -e '.summary.CRITICAL == 0 and (.summary.non_scored_count // 0) == 0'
```

`--gate` itself already fails closed: any `non_scored` finding (coverage gap, declined manifest — a scope that was never meaningfully evaluated) fails the gate at any threshold.

A tool that isn't installed is skipped, not treated as an error — `gossamer audit` runs against whatever subset of the suite is present.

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
| `id` | string | Unique identifier, tool-prefixed (`PW-`, `TW-`, `VS-`, `ML-`) |
| `severity` | string | `CRITICAL` \| `HIGH` \| `MEDIUM` \| `LOW` \| `INFO` |
| `category` | string | Machine-readable slug, drawn from a shared taxonomy |
| `location` | string | File, line, or step reference |
| `non_scored` | bool | Optional. True when the severity is a schema-required placeholder rather than a real risk assessment (e.g. nothing was evaluated for this finding's scope). Fail-closed: any non-scored finding fails `gossamer audit --gate` regardless of threshold |

Each tool validates its own `--json` output against this schema in CI, so drift is caught before it reaches `gossamer audit` or Web.

---

## Architecture

Every suite member is fully offline in the integrated scan path — `gossamer audit` never passes a network-using flag (pipewatch's standalone `pin-audit --verify-shas`, an opt-in GitHub API check, is never invoked by the suite). Exactly one optional integration point — VSac's digest mode, consuming a signed snapshot from `gossamer-threat-feed` — touches the public internet, and only when explicitly enabled. `gossamer-threat-feed` itself stands alone: it requires no Gossamer installation to publish or be consumed, and nothing in this suite requires it to exist.

```
tokenwatch · pipewatch · Molt · VSac (local)     — fully offline, always
VSac --digest, Web (backended)                   — optional, verified pull from
                                                    gossamer-threat-feed
```

---

## Versioning

Every suite member versions independently. This repository's `pyproject.toml` pins compatible ranges per tool; a tool's breaking change is a pin update here, not a coordinated suite release.

---

## Repository structure

```
TheVoidThatConsumes/
├── tokenwatch/             independent repo, own CI and releases
├── pipewatch/              independent repo, own CI and releases
├── molt/                   independent repo, own CI and releases
├── vsac/                   independent repo, own CI and releases
├── gossamer-threat-feed/   independent repo, own release cadence
└── gossamer-suite/         this repository — CLI, schema, Web
```

---

## Status and roadmap

| Tool | Status | Next milestone |
|---|---|---|
| tokenwatch | Live (0.7.0) | Suite branding pass |
| pipewatch | Live (0.7.1) | — |
| gossamer-suite (this repo) | Core CLI/schema/aggregate/validation done | Suite branding pass |
| Molt | Design phase | Canonicalization specs (IAM JSON → Dockerfile → Kubernetes → nginx), then `baseline.py` |
| VSac | Live (0.3.0) | Digest tier (KEV/OSSF correlation), then license compliance |
| gossamer-threat-feed | Unstarted — last in build sequence | Signing pipeline and key distribution |
| Web | Phases 1–2 done | Backended mode via `gossamer-threat-feed` |

---

## License

- **Code**: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- **Documentation**: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
