# Releasing the Gossamer suite

Ordered steps to close the release-dependent residuals of the core repo's
self-audit. Steps that need a human with credentials are marked
**CREDENTIALS**. Run them in this order: extras must not point at versions
that do not exist yet, and baselines must be refreshed after the tool
releases, not before.

## 0. Preconditions

- Clean checkout of `gossamer-suite` main; `python3 -m pytest tests/ -q` and
  `python3 scripts/check_build.py` are green.
- The `self-audit` job in `.github/workflows/suite.yml` is the acceptance
  gate: `gossamer audit --gate HIGH --require-tools` plus aggregate schema
  validation.

## 1. Release tokenwatch (baseline support: TW-26 + TW-28)

**CREDENTIALS:** tokenwatch repo write access + PyPI publish token.

- Release the tokenwatch version that contains `.tokenwatch.baseline`
  auto-discovery, `--baseline`, and the TW-28 full-key-block PEM identity.
- Record the released version (used in step 4).

## 2. Release VSac (refresh exit behavior)

**CREDENTIALS:** vsac repo write access + PyPI publish token.

- Release the VSac version whose `refresh` exit behavior CI relies on:
  `vsac refresh .` must prime the cache and exit non-zero on failure
  (the audit itself stays offline).
- Record the released version.

## 3. Release pipewatch

**CREDENTIALS:** pipewatch repo write access + PyPI publish token.

- Release the pipewatch version carrying the baseline/audit behavior the
  self-audit uses.
- Record the released version.

## 4. Bump the extras minimums in `pyproject.toml`

- Raise `tokenwatch-cli`, `pipewatch-cli`, and `vsac` lower bounds to the
  versions released in steps 1-3; keep the `<1.0` upper bounds.
- `pip install -e ".[dev]"`, then re-run pytest and `check_build.py`.
- Commit with the release note. **No credentials needed.**

## 5. Refresh the committed pipewatch baseline (after merge)

**CREDENTIALS:** `PIPEWATCH_HMAC_KEY` (maintainer-held secret; optionally also
a GitHub Actions secret if CI should verify a signed baseline).

```bash
PIPEWATCH_HMAC_KEY=... pipewatch baseline --repo .
ssh-keygen -Y sign -f /mnt/signing-keys/suite-secrets/gossamer-suite-release-ed25519.pub -n file .pipewatch_baseline
git add .pipewatch_baseline .pipewatch_baseline.sig
git commit -m "baseline: refresh after <pipeline change>"
```

This must be its own follow-up commit with no pipeline edits, otherwise it
reports drift against itself. Unsigned baselines are accepted only while no
key is configured.

The detached Ed25519 signature over each baseline is the durable check
(namespace `file`, trust anchor `.github/allowed_signers`); CI verifies it
before any HMAC signing step. The key is unlocked in the agent
(`ssh-add <key>`) by its holder -- never pasted into a prompt or CI secret.
Re-sign whenever a baseline changes; a stale signature fails the self-audit
job on purpose.

## 6. Update `.tokenwatch.baseline` if fingerprints change

**CREDENTIALS:** a machine with tokenwatch installed; `TOKENWATCH_STATE_KEY`
only if you want to commit a signed baseline.

- Run `tokenwatch scan . --history --json`, take the PEM finding's
  fingerprint and update the matching entry (`fingerprint`, `reason`,
  `expires`). Exact fingerprints only -- no wildcards.
- Optionally sign before committing:
  `TOKENWATCH_STATE_KEY=... python -c "from tokenwatch.baseline import sign_file; sign_file('.tokenwatch.baseline')"`.
- Re-sign the Ed25519 detached signature (required when the file changes):
  `ssh-keygen -Y sign -f /mnt/signing-keys/suite-secrets/gossamer-suite-release-ed25519.pub -n file .tokenwatch.baseline`.
- `python3 -m pytest tests/test_baseline.py tests/test_ci.py -q`.

## 7. Confirm the self-audit is green in CI

**CREDENTIALS:** repository admin to set secrets (Settings -> Secrets and
variables -> Actions -> New repository secret).

- `TOKENWATCH_STATE_KEY` is optional legacy HMAC support: CI verifies
  baselines, it never re-signs them (a rewrite would invalidate the Ed25519
  signature that CI checks first).
- Optionally configure `PIPEWATCH_HMAC_KEY` if the pipewatch baseline is
  signed and CI should verify it.
- Push and confirm the `suite` workflow's self-audit job passes:
  `gossamer audit --gate HIGH --require-tools` is green, and
  `gossamer validate-schema --kind aggregate` accepts its output.

## 8. Verify the release provenance (PEP 740)

Every tag-triggered release publishes with Trusted Publishing, so PyPI
records an attestation per artifact. Verify it (no credentials needed):

```bash
pip install pypi-attestations
python -m pypi_attestations verify pypi \
  --repository https://github.com/TheVoidThatConsumes/gossamer-suite \
  pypi:gossamer_suite-<version>-py3-none-any.whl
python -m pypi_attestations verify pypi \
  --repository https://github.com/TheVoidThatConsumes/gossamer-suite \
  pypi:gossamer_suite-<version>.tar.gz
```

Record the verified SHA-256 values here (they are also on PyPI's file page):

| Version | Artifact | SHA-256 | Verified |
|---|---|---|---|
| 0.2.3 | gossamer_suite-0.2.3-py3-none-any.whl | `93952abb76cfe66d275d78801ab8b205ec2e1603645b398d729b051328ef49ba` | 2026-12-22 |
| 0.2.3 | gossamer_suite-0.2.3.tar.gz | `159e9c7c45b510c8fcbd2ab2d7c87abdc09cf51c225e0def50b96bde6adca26b` | 2026-12-22 |

## 9. Dependabot updates

Dependabot runs monthly (`pip` and `github-actions`, see
`.github/dependabot.yml`). The two kinds have different lifecycles:

- **pip PRs** are ordinary review-and-merge: they do not touch workflows.
- **github-actions PRs** bump a pinned SHA, which changes step fingerprints.
  The `self-audit` job on that PR is therefore red **by design** (the gate is
  working, not broken). Merge it deliberately (admin bypass is allowed), then
  in the same maintenance window:
  1. `pipewatch baseline --repo .` and re-sign
     `.pipewatch_baseline.sig` (section 5).
  2. `tokenwatch scan . --history --json`; refresh `.tokenwatch.baseline` if
     fingerprints changed (section 6).
  3. Re-run `gossamer audit --gate HIGH --require-tools` and confirm green.

For the member repos the same rule applies: a workflow edit invalidates
tokenwatch's `.tokenwatch_state` (run `tokenwatch init --force` after merge
and commit the refreshed state) and pipewatch's baseline (re-run
`pipewatch baseline` with the HMAC key). Batch these merges instead of
merging them one at a time.

## Trust model

- `.tokenwatch.baseline` and `.pipewatch_baseline` are ordinary repository
  files: anyone who can write the repo can edit them. Treat baseline changes
  as security-relevant review, like workflow changes.
- Signing (`TOKENWATCH_STATE_KEY`, `PIPEWATCH_HMAC_KEY`) makes tampering
  detectable, but only if the *signed* file is committed by a key holder.
  CI-side signing removes the warning; it signs whatever is checked out and
  is therefore not tamper-evidence on its own.
- Ed25519 detached signatures (`.sig` files) are the primary baseline
  integrity signal: the private key stays with its holder on the signing
  drive, CI only ever sees the public `allowed_signers`. HMAC remains for
  automation (workflow state) and legacy verification until TW-I7/PW-I9.
- Release signing key (Ed25519): `SHA256:MJWreWkvwq4kI8NYk77Ncmj8d4V3IessVIWs35512wU`.
  Signed tags and baseline signatures verify against
  `.github/allowed_signers` (`git tag -v`, `ssh-keygen -Y verify`).
- Keys are never printed: no `echo`, no `set -x`, no logging of secret env
  vars.
