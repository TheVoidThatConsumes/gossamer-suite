# Schema change — `non_scored` field on findings

**Owner:** gossamer-suite controller (this repo's `finding-envelope.schema.json` + `aggregate.py`)
**Trigger:** VSac's `gate_passed()` bug report — a repo that was never meaningfully evaluated
(all findings `coverage-gap` or a declined-manifest `lookup-error`) can currently report a
passing gate, because `gate_passed()` only reads severity counts, and non-severity-scale
findings still occupy a real severity bucket (`INFO`/`MEDIUM`) purely to satisfy the schema's
required field.

**Design chosen, and why not the alternatives:** a category-level blocklist (e.g. "coverage-gap
and lookup-error never gate-pass") cannot work — VSac's own bug report proves it: `lookup-error`
means a real, gate-worthy MEDIUM finding in its original usage (a refresh-time OSV/registry
fetch failure), and a "nothing was evaluated" placeholder in its newer declined-manifest usage.
Same category, same tool, different meaning depending on which run produced it. The distinction
has to live on the individual finding, not on the category as a whole.

---

## 1. `finding-envelope.schema.json` — additive, optional, backward-compatible

Add to `$defs.finding.properties`:

```json
"non_scored": {
  "type": "boolean",
  "description": "True if this finding's severity is a schema-required placeholder rather than a real risk assessment -- signals that meaningful evaluation could not proceed for this finding's scope (e.g. no cache entry, no baseline, declined manifest format). Absent or false means this finding participates in normal severity-based gating."
}
```

Not added to `required`. Every existing finding from every tool that doesn't set this field
defaults to normal scored behavior — zero disruption to any currently-passing schema validation
anywhere in the suite.

## 2. `aggregate.py` — `gate_passed()` gets an unconditional second check

```python
def gate_passed(report: dict, threshold: str = "HIGH") -> bool:
    """True if no findings at or above the threshold severity, AND no
    non-scored findings exist anywhere in the report (a non-scored finding
    means meaningful evaluation didn't happen for that finding's scope --
    fail-closed here regardless of severity threshold, same principle as
    VSac's and pipewatch's own per-tool exit-code policies)."""
    idx = SEVERITIES.index(threshold)
    blocking = SEVERITIES[: idx + 1]
    severity_ok = all(report["summary"].get(s, 0) == 0 for s in blocking)
    non_scored_ok = report["summary"].get("non_scored_count", 0) == 0
    return severity_ok and non_scored_ok
```

## 3. `aggregate.py` — `summary` gets a `non_scored_count` field

Populated during merge, alongside the existing per-severity counts:

```python
summary["non_scored_count"] = sum(
    1 for f in all_findings if f.get("non_scored") is True
)
```

Visible in the report itself, not just silently affecting the gate's boolean output — a CI
consumer reading the JSON directly (not just checking the exit code) can see *why* a gate
failed, distinct from "some severity threshold was exceeded."

## 4. `aggregate-report.schema.json`

`summary`'s `$ref` already points at `finding-envelope.schema.json#/$defs/summary` — that shared
definition needs `non_scored_count` added the same way (optional, `type: integer`, `minimum: 0`),
so both single-tool and aggregate reports can carry it without needing two separate schema edits.

---

## Not in scope for this change

- No change to any tool's own exit-code policy — this is purely about the *aggregate* gate and
  report visibility. VSac and pipewatch's own standalone `--json` exit codes are unaffected.
- No retroactive requirement that every tool adopt `non_scored` — it's opt-in per finding, and a
  tool with no non-severity-scale categories (tokenwatch, currently) has no reason to ever set it.
---

## Addendum (Aug 19 2026) — `non_scored` is now emitted by real tools

The mechanism above is no longer latent: three suite members emit
`non_scored: true` on their non-severity-scale findings, closing the
"never-evaluated repo passes the gate" bug with real traffic:

- **VSac**: `coverage-gap` findings always carry `non_scored: true`; a
  declined-manifest `lookup-error` (the synthetic finding from
  `_emit_unsupported_manifest`, marked `declined_manifest: true`) carries
  it too. A refresh-failure `lookup-error` remains scored (MEDIUM) — per
  the per-finding distinction locked in this document. (vsac/schema.py
  `_is_non_scored`.)
- **pipewatch**: the baseline-missing path (previously a bare stderr
  string under `--json`) now emits a coverage-gap envelope
  (`PW-GAP-001`, non_scored, exit 1) — see pipewatch's Addendum 4.
- **tokenwatch** (update Dec 22 2026): every `scan-coverage-gap` finding
  carries `non_scored: true` (shallow clone, history timeout,
  commit-listing failure, unreadable/oversized blob, ignore-hidden
  history). The earlier note that tokenwatch "never sets the field" is
  superseded; no schema change was needed (`non_scored` was already
  optional and `non_scored_count` is in `$defs.summary`).

---

# Core CLI/schema decisions (December 2026 audit)

These are the decisions behind the core-repo fixes; each has a regression
test in `tests/`.

## Schema version compatibility policy

`schema_version` is `"1.0"` in both `finding-envelope.schema.json` and
`aggregate-report.schema.json`. Policy:

- **Additive, optional changes keep 1.0** -- a new optional property, a new
  `$defs` entry, or a taxonomy slug addition. Consumers that ignore unknown
  fields (both schemas set `additionalProperties: true` where appropriate)
  keep working unchanged.
- **Breaking changes bump the version** and require lockstep updates in
  every producer and consumer (suite tools, Web, Ocelli) in the same
  release window: removing/renaming a field, changing a type, making an
  optional field required, or tightening validation so previously-valid
  output is rejected.
- Consumers must treat an unknown `schema_version` as unsupported and fail
  closed rather than best-effort parse it.
- `scripts/check_build.py` asserts both schema files declare the same
  `const`, so a partial bump fails the build.

## `gossamer audit` exit codes

- Without `--gate`, audit is **advisory for findings**: it prints the report
  and exits 0 even with CRITICAL findings. It still exits 1 when a tool
  errored (crash/timeout/invalid envelope) -- an incomplete audit is not a
  clean audit.
- With `--gate SEV`, it exits non-zero on any finding at/above `SEV`, any
  non-scored finding (always fail-closed), or any tool error.
  `--allow-tool-errors` opts out of only the last check.
- `--require-tools` makes a run that executed no tools fail, with or
  without `--gate`; an empty audit is not a clean audit.
- The README's old "every command exits non-zero on findings" principle was
  wrong for the suite CLI (it is true of the individual tools); it now
  describes gate behavior explicitly.

## Tool errors, envelope validation, and gating

Each tool's parsed envelope is validated against
`finding-envelope.schema.json` (plus the category taxonomy) before any
finding is merged. A tool that crashes, times out, emits non-JSON, emits a
non-object, or emits a schema-invalid envelope is recorded in `errors` and
contributes no findings. Errors block `--gate` by default. Unknown
severities or a string `non_scored` therefore become errors instead of
silently escaping the severity or non-scored counts.

`audit --json` refuses to emit non-JSON values (`allow_nan=False`): NaN and
Infinity are accepted by Python's `json` module but rejected by strict
consumers such as the Web dashboard's `JSON.parse`.

## Attribution and repository identity

- Errors and warnings are attributed by the **registry spec name**, never a
  tool's self-reported `tool` field (that field is spoofable; wyrm reported
  `wyrmwood` before 0.5.0 and reports `wyrm` since). Envelope validation
  still requires `tool` to be a string.
- `repo` in the aggregate report is the **absolute** normalized path
  (`os.path.abspath`), not whatever relative spelling was passed on the
  command line, so reports from different working directories identify the
  same repository.

## Per-tool timeout

`--timeout SECONDS` (default 300) bounds each tool. On POSIX the whole
process group is killed on timeout, so a tool's spawned workers do not
outlive the audit; other platforms kill the direct child.

## wyrm is not part of repo audits

`ToolSpec.repo_audit=False` for wyrm: its findings describe the host's
wireless environment, not the repository under audit, so including it would
fail a repo gate for unrelated reasons (and poison CI self-audits). It stays
in the registry for `gossamer status` and the `gossamer wyrm ...`
passthrough. `tools_run`/`tools_missing` in aggregate reports exclude it.

## Web report-import contract

Web applies a **minimal client-side shape guard** (`reportShapeErrors` in
`static/lib/format.js`) to user-imported reports -- object shape, findings
array of objects, string id/severity/category/title/location, known
severity, boolean `non_scored`, array dependencies. It is not a JSON Schema
validator. The authoritative validation is `gossamer validate-schema --kind
aggregate` and the server that stores reports; the aggregate schema
description now says exactly that instead of claiming Web fully validates.

## Accepted findings (tokenwatch TW-26 baseline)

`.tokenwatch.baseline` is a versioned JSON allowlist of exact fingerprints
(auto-discovered by tokenwatch at the scanned path). Every entry needs a
human `reason` and an `expires` date; wildcards, malformed entries, and HMAC
failures are rejected, and an expired entry stops matching. tokenwatch keeps
an accepted finding visible in the envelope (`accepted: true`, severity
`INFO`) instead of hiding it.

`aggregate.py` excludes `accepted: true` findings from its recomputed
severity buckets and adds `accepted_count` to `summary`, so accepted items
never gate at any `--gate` threshold while staying in `findings`. `total`
still counts every merged finding. `non_scored_count` counts every finding,
accepted or not -- a coverage gap is never suppressible, so acceptance
cannot mask it.

The baseline is attacker-writable (it is an ordinary repo file): treat
changes to it as security-relevant review. It carries a detached Ed25519
signature (`.tokenwatch.baseline.sig`, see "Baseline trust" below) and,
when `TOKENWATCH_STATE_KEY` is set, an HMAC inside the document too.
`tests/test_baseline.py` re-derives the live blob fingerprint and checks the
expiry, so a stale acceptance fails CI instead of silently no longer
matching.

In CI, the self-audit job signs the checked-out baseline when the
`TOKENWATCH_STATE_KEY` repository secret is available, and otherwise
proceeds unsigned with tokenwatch's warning visible. The key is never
printed. CI-side signing is not tamper-evidence -- it signs whatever entries
are checked out -- so the durable trust path is a maintainer-signed baseline
committed from a machine holding the key. Configure the secret in GitHub:
Settings -> Secrets and variables -> Actions -> New repository secret.
Release and refresh steps: `RELEASING.md`.

## Self-audit preconditions (CI)

The suite CI self-audit keeps the gate at `--gate HIGH` with no
`--allow-tool-errors`.

- `.pipewatch_baseline` is committed, and CI only verifies that it parses and
  names an existing commit. It is never regenerated in the same checkout --
  that made drift detection vacuous. It carries a detached Ed25519 signature
  (`.pipewatch_baseline.sig`, see "Baseline trust" below); set
  `PIPEWATCH_HMAC_KEY` to sign the document itself too. When an intentional
  pipeline change trips `workflow-step-tampering` (including a Dependabot
  bump of a pinned action SHA), review the diff, merge, then run
  `pipewatch baseline` on the merged commit and commit the refreshed file in
  a follow-up (with no pipeline edits in it, that follow-up is green).
  Lifecycle: `RELEASING.md` section 9.
- The job runs `vsac refresh .` before the audit. The audit itself stays
  offline; refresh is the one explicit network step, and a refresh failure
  fails the job. Without it, an empty cache produces non-scored coverage gaps
  that always block the gate.
- No PEM-shaped literal exists anywhere in the tree (fixtures assemble
  headers at runtime) and there is no `.tokenwatchignore`. Known limitation:
  `tokenwatch --history` still reports the fake PEM blob committed in
  c58d8e0. Removing that requires a history rewrite (e.g. a squash before
  merge); until then the historical finding blocks the gate by design rather
  than being permanently ignored.

## Baseline trust (Ed25519 primary, HMAC legacy)

Baselines are reviewed allowlists, and anyone who can write the repo can edit
them. The integrity signal is layered:

- **Ed25519 detached signatures are primary.** `.pipewatch_baseline.sig` and
  `.tokenwatch.baseline.sig` are OpenSSH signatures over the exact committed
  file bytes, verified in CI (`ssh-keygen -Y verify`) against the committed
  `.github/allowed_signers` (namespace `file`) *before* any HMAC signing step
  can rewrite the files. The private keys live on the signing drive and are
  unlocked by their holder; CI only ever sees public keys.
- **HMAC stays for automation and legacy verification.** `TOKENWATCH_STATE_KEY`
  (baseline document + workflow state) and `PIPEWATCH_HMAC_KEY` (baseline
  document) are symmetric and can be recomputed by anyone holding them, so
  they are weaker evidence than the Ed25519 signature. In-tool Ed25519
  verification is roadmap (TW-I7/PW-I9); until it lands, the CI-side check is
  the Ed25519 gate.
- **Git tags use the same keys** in the `git` namespace (`git tag -s`,
  `gpg.format=ssh`), verified with `git tag -v` against `allowed_signers`.
- Rotating or losing a key is a deliberate maintainer action; nothing depends
  on a key being available to CI for verification.

## gossamer-web Python floor

`gossamer-web` declares `requires-python >=3.9` while the suite CLI declares
`>=3.12`. This is intentional: it is an assets-only package whose Python code
is `pathlib` only, and non-suite consumers (e.g. Ocelli) must not be forced
onto the suite CLI's floor. If the package ever ships runtime code using
3.12-only syntax, both floors must move together.

