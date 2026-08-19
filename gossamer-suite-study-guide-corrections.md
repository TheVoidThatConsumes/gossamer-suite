# Study Guide — Draft Corrections

Cross-checked 2026-08-19 against current repo state (gossamer-suite `main`,
tokenwatch, pipewatch, vsac working trees). The PDF is a snapshot and has
drifted in six places. Apply these to the study-guide source, then delete this
file. Every replacement below was verified against the cited source.

---

## §4 — The Shared Finding Schema

**Stale:** the field table (required-core-fields list) and surrounding prose
don't mention `non_scored`, the summary doesn't mention `non_scored_count`,
and there is no gate-fail-closed rule anywhere in the section.

The example envelope JSON itself is still schema-valid (both fields are
optional) and can stay as-is — pipewatch's real output carries neither.

**Replacement — add to the field table, after the `location` row:**

```
non_scored        Optional boolean. True when this finding's severity is a
                  schema-required placeholder rather than a real risk
                  assessment — signals that meaningful evaluation could not
                  proceed for this finding's scope (e.g. no cache entry, no
                  baseline, declined manifest format). Absent or false means
                  the finding participates in normal severity-based gating.
```

**Replacement — add to the summary description** (after the severity-count
sentence): the summary may also carry `non_scored_count` (the number of
findings marked `non_scored`), which the merged aggregate report preserves.

**Replacement — add a paragraph after the extension-fields paragraph**
(§4's "additionalProperties" discussion):

> The gate fails closed on non-scored findings. `gossamer audit --gate`'s
> `gate_passed()` checks severity counts as expected, but also refuses to
> pass if `non_scored_count` is non-zero — at any threshold. A repo that was
> never meaningfully evaluated must never report a passing gate, so a
> coverage gap, a declined manifest, or any other "could not assess" finding
> is fail-closed by construction, independent of severity.
> (Source: `gossamer/aggregate.py:122-123`; regression tests in
> `tests/test_gate.py`.)

---

## §5.1 — tokenwatch

**Stale:** nothing about scan coverage. Add to the end of the "What it
does" prose:

> If the repo is a shallow clone, `--history` silently sees fewer commits
> than actually exist upstream. That truncation is emitted as a first-class
> `scan-coverage-gap` finding (not a stderr warning a CI log can swallow),
> so the envelope itself shows the scan's coverage was incomplete — re-run
> against a full clone (`git fetch --unshallow`) for complete coverage.
> (Source: `tokenwatch/history_walker.py` `shallow_coverage_gap_finding`.)

---

## §5.2 — pipewatch

**Stale:** the "What it does" prose and the owned-categories list predate
the baseline-fingerprinting work.

**Replacement — extend "What it does"** (append to the existing sentence
about workflow chains):

> ...and multi-step "workflow chains" where a write-permissioned workflow is
> reachable indirectly through another trigger. It also fingerprints the
> steps of tracked pipeline files against a baseline — an injected,
> modified, or removed step is a `workflow-step-tampering` finding — and
> flags jobs that run on self-hosted runners, which are not ephemeral and
> may persist state between runs.

**Replacement — categories it owns** (3 slugs added):

```
pull-request-target, script-injection, permission-misconfig,
mutable-pin, invalid-pin, workflow-chain, runner-drift,
pipeline-file-change, workflow-step-tampering, self-hosted-runner
```

New slugs in detail:
- `workflow-step-tampering` (PW-STEP-###) — HIGH when a step's fingerprint
  changed (possible injected command or swapped action) or a step was
  added; MEDIUM when removed (or when the current file can't be YAML-parsed
  and pipewatch can't confirm removal).
- `pipeline-file-change` — fallback for a tracked pipeline file that
  changed but matched no more specific finding (or couldn't be analyzed).
- `self-hosted-runner` (PW-RUNNER-###) — INFO; a job running on a
  self-hosted runner, which elevates the risk of the job's other findings.

---

## §5.3 — VSac

**Stale 1:** the three-command list (`vsac refresh` / `vsac scan` /
`vsac digest`) — there is now a fourth command.

**Replacement — add after `vsac scan`:**

```
vsac sbom         emits a CycloneDX 1.7 or SPDX 2.3 BOM from the
                  dependency manifest   (zero network calls)
```

`vsac sbom` is a data-export command: stdout IS the BOM document (no
finding-envelope contract). License fields are best-effort enrichment from
the refresh cache only, so a BOM works before `refresh` has ever run.
Formats are the current official spec versions, validated against the
official schemas; both are named in EU CRA (Regulation (EU) 2024/2847,
Article 13 / Annex I) guidance for machine-readable SBOMs. CRA minimum
coverage (top-level dependencies) is exactly what the manifest parsers
produce — every component is `scope: required` (CycloneDX) / `DEPENDS_ON`
from the root package (SPDX). (Source: `vsac/sbom.py`, `vsac/DECISIONS.md`
§11.)

**Stale 2:** the two-mode capabilities row reads "CVE (via OSV), SBOM,
license, slopsquatting+" — license compliance is still not implemented.

**Replacement — local-scan capabilities row:** `CVE (via OSV), SBOM,
slopsquatting; license compliance still on the roadmap`.

---

## §6 — The Meta-Package

**Stale:** the "known, currently open gap" paragraph — it's closed.

**Replacement — replace the final paragraph of §6** ("A known, currently
open gap..." through "...owned by the meta-package maintainer."):

> `gossamer validate-schema` accepts both report shapes: it detects whether
> the input is a single-tool finding envelope or a merged aggregate report
> (`detect_schema_kind`), and `--kind tool|aggregate` forces either side
> explicitly. Both validate against their respective bundled schemas; the
> aggregate schema `$ref`s into the finding-envelope schema's shared
> definitions rather than duplicating them, so the two can never silently
> drift apart. (Source: `gossamer/validate.py`.)

---

## §8 — Category Taxonomy and Severity Defaults

**Stale:** the per-tool taxonomy table (rows for tokenwatch and pipewatch
are short; the VSac row is truncated).

**Replacement — taxonomy table rows:**

```
tokenwatch            secret-exposure, scan-coverage-gap
pipewatch             pull-request-target, script-injection, permission-misconfig,
                      mutable-pin, invalid-pin, workflow-chain, runner-drift,
                      pipeline-file-change, workflow-step-tampering, self-hosted-runner
Molt                  config-drift, artifact-integrity
VSac                  known-vulnerability, actively-exploited, malicious-package,
                      slopsquatting, license-conflict, dependency-outdated,
                      dependency-stale, lookup-error, coverage-gap
```

**Add to the VSac advisory-severity table's coverage-gap row** (it already
says "not a severity-scale finding"): also note that coverage-gap findings
are marked `non_scored: true` (see §4) so the fail-closed gate treats them
correctly; consumers key off `non_scored`, never off the INFO placeholder.

---

## §11 — Current Build Status and Roadmap

**Stale:** two table rows.

**Replacement — gossamer-suite row:**

```
gossamer-suite (meta-package)         Core CLI/schema/aggregate logic in place;
                                      aggregate-report validation wired
                                      (validate-schema --kind tool|aggregate)
```

**Replacement — VSac row:**

```
VSac                                  Local scan tier (refresh/scan split) shipped;
                                      SBOM export (CycloneDX 1.7 / SPDX 2.3) shipped;
                                      digest tier is the next build
```

---

## Verified-unchanged (no correction needed)

- §9 licensing line ("Apache 2.0 for all code, CC BY 4.0 for documentation,
  consistently across every suite member") — accurate since pipewatch's
  relicense; was the old mismatch, now resolved.
- §4 example envelope JSON — optional fields, still schema-valid.
- §3 network trust boundary, §7 scan flow, §10 rejected scope, §12 glossary
  — no drift found.

End of draft corrections. Delete this file once applied.
