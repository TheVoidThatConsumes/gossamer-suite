"""Guards for the GitHub Actions wiring (CORE-22/CORE-24).

Text-based on purpose: the repo has no yaml dependency, and these are the
specific lines whose removal would silently disable CI coverage.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

from gossamer.aggregate import SEVERITIES, gate_passed

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"


def _workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text()


def _self_audit_report(findings):
    """Mirror aggregate()'s summary math for the simulated self-audit."""
    summary = {s: 0 for s in SEVERITIES}
    scored = [f for f in findings if f.get("accepted") is not True]
    for f in scored:
        summary[f["severity"]] += 1
    summary["total"] = len(findings)
    summary["accepted_count"] = len(findings) - len(scored)
    summary["non_scored_count"] = sum(1 for f in findings if f.get("non_scored") is True)
    return {
        "schema_version": "1.0", "suite": "gossamer",
        "timestamp": "2026-12-22T00:00:00Z", "repo": "/repo",
        "tools_run": ["tokenwatch", "pipewatch", "vsac"], "tools_missing": [],
        "errors": [], "warnings": [], "findings": findings, "summary": summary,
    }


# Report shapes the independent verifier observed while auditing this repo.
_PEM_HIGH = {"id": "TW-PRIVATEKEY-001", "severity": "HIGH", "category": "secret-exposure",
             "title": "private key", "location": "tests/test_ci.py:88"}
# After the TW-26 baseline: accepted findings stay visible at INFO.
_PEM_ACCEPTED = {**_PEM_HIGH, "severity": "INFO", "accepted": True,
                 "location": "c58d8e0ff6:packages/gossamer-web/tests/ui_logic.test.mjs:249"}
_VS_GAP = {"id": "VS-GAP-001", "severity": "INFO", "category": "coverage-gap",
           "title": "jsonschema missing from local cache", "location": ".", "non_scored": True}
# After `vsac refresh`: only scored findings remain (INFO does not gate HIGH).
_VS_STALE = {"id": "VS-STALE-001", "severity": "INFO", "category": "dependency-stale",
             "title": "rfc3339-validator has not been updated in over 2 years", "location": "."}
_PW_DRIFT = {"id": "PW-STEP-001", "severity": "HIGH", "category": "workflow-step-tampering",
             "title": "step changed since baseline", "location": ".github/workflows/x.yml::j::step[0]"}


def test_suite_workflow_runs_tests_and_build_check():
    text = _workflow("suite.yml")
    assert "python -m pytest tests/ -q" in text
    assert "python scripts/check_build.py" in text
    assert 'python-version: ["3.12", "3.13", "3.14"]' in text


def test_suite_workflow_self_audits_with_gate_and_schema_validation():
    text = _workflow("suite.yml")
    assert "gossamer audit --repo . --gate HIGH --require-tools --json" in text
    assert "gossamer validate-schema --kind aggregate" in text
    # The repo-audit tools come from this repo's extras; wyrm must not be
    # installed into the self-audit or it would poison the gate.
    assert '[tokenwatch,pipewatch,vsac]' in text
    assert "wyrm" not in text.split("pip install")[1].split("\n")[0]


def test_all_workflows_declare_least_privilege():
    """No workflow should run with the default write-all token."""
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text()
        assert "permissions:" in text, path.name
        assert "contents: read" in text, path.name


def test_self_audit_gate_is_not_weakened():
    """An unaccepted PEM HIGH, a non-scored coverage gap, and any combination
    of them must still fail. No lower threshold and no --allow-tool-errors."""
    assert gate_passed(_self_audit_report([_PEM_HIGH]), "HIGH") is False
    assert gate_passed(_self_audit_report([_VS_GAP]), "HIGH") is False
    assert gate_passed(_self_audit_report([_PEM_HIGH, _VS_GAP]), "HIGH") is False
    text = _workflow("suite.yml")
    assert "--gate HIGH" in text
    assert "--allow-tool-errors" not in text


def test_accepted_pem_and_refreshed_vsac_pass():
    """The intended post-fix report: the fake PEM is accepted (INFO) and the
    primed VSac cache leaves only scored INFO findings."""
    assert gate_passed(_self_audit_report([_PEM_ACCEPTED, _VS_STALE]), "HIGH") is True


def test_accepted_does_not_mask_a_coverage_gap():
    assert gate_passed(_self_audit_report([_PEM_ACCEPTED, _VS_GAP]), "HIGH") is False


def test_pipewatch_drift_fails_until_baseline_refreshed():
    """Documented follow-up: the committed baseline predates this change, so
    the workflow edits are reported as HIGH drift. That is the gate working;
    the baseline is refreshed deliberately after merge, not regenerated in CI."""
    assert gate_passed(_self_audit_report([_PW_DRIFT]), "HIGH") is False


def test_vsac_cache_is_primed_before_the_audit():
    """An empty VSac cache yields non-scored coverage gaps that always block
    the gate. The job refreshes first (explicit network step) and the audit
    itself stays offline; a refresh failure fails the job."""
    text = _workflow("suite.yml")
    assert "vsac refresh" in text
    assert text.index("vsac refresh") < text.index("gossamer audit")


def test_pipewatch_baseline_is_committed_and_verified_not_regenerated():
    """A baseline generated in the same checkout makes drift detection
    vacuous. The committed file is the reviewed reference; CI verifies it."""
    raw = (ROOT / ".pipewatch_baseline").read_text().strip()
    try:
        commit = json.loads(raw)["commit"]
    except (json.JSONDecodeError, KeyError):
        commit = raw
    assert len(commit) in (40, 64)
    assert not set(commit.lower()) - set("0123456789abcdef")
    # The referenced commit must exist in this clone.
    subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, check=True)

    text = _workflow("suite.yml")
    assert ".pipewatch_baseline" in text
    # Prose may explain the update procedure; there must be no command that
    # regenerates the baseline during the run.
    assert "run: pipewatch baseline" not in text
    assert "pipewatch baseline --repo" not in text


def test_ed25519_baseline_signatures_exist_and_verify():
    """Baselines carry detached Ed25519 signatures checked against the
    committed allowed_signers (namespace "file"). The HMAC paths inside the
    tools stay for automation/legacy until TW-I7/PW-I9."""
    for name in (".pipewatch_baseline", ".tokenwatch.baseline"):
        sig = ROOT / (name + ".sig")
        assert sig.is_file() and sig.stat().st_size > 0, sig
        ssh_keygen = shutil.which("ssh-keygen")
        if ssh_keygen is None:
            continue
        with open(ROOT / name, "rb") as data:
            done = subprocess.run(
                [ssh_keygen, "-Y", "verify", "-f", str(ROOT / ".github" / "allowed_signers"),
                 "-I", "lyricalluxor@gmail.com", "-n", "file", "-s", str(sig)],
                stdin=data, cwd=ROOT, capture_output=True,
            )
        assert done.returncode == 0, done.stderr.decode(errors="replace")


def test_ci_verifies_the_ed25519_baselines_before_hmac_signing():
    text = _workflow("suite.yml")
    assert "verify the Ed25519 baseline signatures" in text
    assert "ssh-keygen -Y verify" in text
    assert "-n file -s \"$f.sig\"" in text
    # The HMAC signing step rewrites .tokenwatch.baseline in the runner, so
    # the committed Ed25519 signature must be verified before it.
    assert text.index("ssh-keygen -Y verify") < text.index("sign_file('.tokenwatch.baseline')")


def test_tokenwatch_baseline_is_present_and_verified_by_ci():
    assert (ROOT / ".tokenwatch.baseline").is_file()
    text = _workflow("suite.yml")
    assert ".tokenwatch.baseline" in text
    # tokenwatch auto-discovers it at the scanned path; the audit must scan
    # the repo root for that to work.
    assert "gossamer audit --repo ." in text


def test_ci_has_a_real_tokenwatch_baseline_integration_guard():
    """The unit test mirrors the fingerprint algorithm; CI must also exercise
    the installed tokenwatch and fail loudly when the baseline stops matching."""
    text = _workflow("suite.yml")
    assert "tokenwatch scan . --history --json" in text
    assert '"PRIVATEKEY"' in text
    assert "f.get(\"accepted\") is not True" in text
    assert "unaccepted HIGH/CRITICAL" in text


def test_ci_signs_tokenwatch_baseline_only_when_key_is_configured():
    """Signing is conditional on the secret and the key is never printed."""
    text = _workflow("suite.yml")
    assert "TOKENWATCH_STATE_KEY: ${{ secrets.TOKENWATCH_STATE_KEY }}" in text
    assert 'if [ -n "${TOKENWATCH_STATE_KEY:-}" ]' in text
    assert "sign_file('.tokenwatch.baseline')" in text
    # Never echo or trace the key.
    assert "echo $TOKENWATCH_STATE_KEY" not in text
    assert 'echo "$TOKENWATCH_STATE_KEY"' not in text
    assert re.search(r"^\s*set -x", text, re.M) is None


def test_release_runbook_covers_the_residual_steps():
    text = (ROOT / "RELEASING.md").read_text()
    for needle in [
        "tokenwatch", "VSac", "pipewatch", "pyproject.toml",
        "PIPEWATCH_HMAC_KEY", "TOKENWATCH_STATE_KEY",
        "gossamer audit --gate HIGH --require-tools",
        ".pipewatch_baseline", ".tokenwatch.baseline", "CREDENTIALS",
    ]:
        assert needle in text, needle


def test_no_pem_shaped_literal_anywhere_in_the_tree():
    """Secret scanners flag PEM headers even in fixtures, so every fixture is
    assembled at runtime. Also: no permanent .tokenwatchignore blind spot."""
    marker = "-----BEGIN " + "PRIVATE" + " KEY-----"
    offenders = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if {".git", "__pycache__", ".pytest_cache"} & set(path.parts):
            continue
        try:
            text = path.read_text()
        except (UnicodeDecodeError, OSError):
            continue  # binary/unreadable files are not scanned by tokenwatch either
        if marker in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, f"PEM-shaped literal found in: {offenders}"
    assert not (ROOT / ".tokenwatchignore").exists()
