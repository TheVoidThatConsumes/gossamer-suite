"""Guard for .tokenwatch.baseline (tokenwatch TW-26/TW-28).

The baseline accepts a small set of known non-scan findings: the fake PEM
fixture in the UI test (matched against its immutable history blob), and a
few false-positive shapes from the Web assets (fetch `credentials` options,
MIME type strings). Entries must stay exact fingerprints (no wildcards),
carry a reason, and not be expired.

IMPORTANT: the fingerprint re-derivation here MIRRORS tokenwatch's algorithm
(baseline.py + scanner_core.py). It cannot prove that the installed
tokenwatch agrees -- if tokenwatch changes the algorithm again, this mirror
must be updated in the same change. The authoritative, non-vacuous check is
the "tokenwatch baseline is effective" step in .github/workflows/suite.yml,
which runs the real tokenwatch in the self-audit job. When tokenwatch is
importable, `test_mirror_matches_real_tokenwatch_fingerprint` also compares
the mirror against the real function.
"""

import hashlib
import importlib.util
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / ".tokenwatch.baseline"

FINGERPRINT_RE = re.compile(r"^twfp1:[0-9a-f]{64}$")
PEM_RE = re.compile(
    "-----BEGIN (RSA |EC |OPENSSH |DSA |)PRIVATE"
    + " KEY-----"
)
PEM_END_RE = re.compile(
    "-----END (?:RSA |EC |OPENSSH |DSA |)PRIVATE"
    + " KEY-----"
)

TOKENWATCH_INSTALLED = importlib.util.find_spec("tokenwatch") is not None


def _git(*args, check=True):
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True,
        errors="replace", check=check,
    )


def _entries():
    document = json.loads(BASELINE.read_text())
    assert document["version"] == 1
    return document["entries"]


def _fingerprint(rule: str, path: str, identity: str, match_sha: str) -> str:
    parts = ["twfp1", rule, path, identity, match_sha]
    return "twfp1:" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _blobs_for_path(path: str) -> list[str]:
    """Every blob ever committed at `path`, discovered deterministically from
    the object graph (no working-tree state, no commit-order dependence)."""
    lines = _git("rev-list", "--objects", "--all", "--", path).stdout.splitlines()
    blobs = set()
    for line in lines:
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and parts[1] == path:
            blobs.add(parts[0])
    return sorted(blobs)


def test_baseline_entries_are_exact_and_unexpired():
    entries = _entries()
    assert entries, "baseline must not be empty"
    for entry in entries:
        assert FINGERPRINT_RE.match(entry["fingerprint"]), entry
        assert not set(entry["fingerprint"]) & set("*?[]"), "wildcards are not allowed"
        assert entry.get("reason", "").strip(), "every entry needs a reason"
        assert date.fromisoformat(entry["expires"]) > date.today(), \
            f"baseline entry expired on {entry['expires']}: {entry['fingerprint'][:20]}..."


def test_pem_baseline_entry_still_matches_the_live_history_blob():
    # Only PEM entries can be re-derived here (the mirror understands PEM
    # blocks); the non-PEM entries accept false-positive shapes from the Web
    # assets and are verified by the real tokenwatch integration guard in CI.
    entries = {e["fingerprint"]: e for e in _entries() if e.get("rule") == "PRIVATEKEY"}
    matched = set()
    for fingerprint, entry in entries.items():
        path = entry["path"]
        blobs = _blobs_for_path(path)
        assert blobs, f"no committed blobs found for {path} (shallow clone?)"
        for blob in blobs:
            content = _git("cat-file", "-p", blob).stdout
            match = PEM_RE.search(content)
            if not match:
                continue
            # TW-28: a PEM finding's identity is the whole block (header +
            # body + footer), not just the displayed header.
            end = PEM_END_RE.search(content, match.end())
            block = content[match.start():end.end()] if end else match.group(0)
            match_sha = hashlib.sha256(block.encode()).hexdigest()
            if _fingerprint(entry["rule"], path, f"blob:{blob}", match_sha) == fingerprint:
                matched.add(fingerprint)
                break
    stale = set(entries) - matched
    assert not stale, f"PEM baseline entries no longer match any live blob: {sorted(stale)}"


@pytest.mark.skipif(
    not TOKENWATCH_INSTALLED,
    reason="tokenwatch not installed -- the CI self-audit integration guard is authoritative",
)
def test_mirror_matches_real_tokenwatch_fingerprint():
    """When tokenwatch is importable, prove the mirrored formula agrees with
    the real one instead of only with itself."""
    from tokenwatch.baseline import finding_fingerprints

    finding = {
        "secret_type": "PRIVATEKEY",
        "file": "fixtures/ui.mjs",
        "match_sha256": "a" * 64,
        "blob": "b" * 40,
    }
    ours = {_fingerprint("PRIVATEKEY", finding["file"],
                         f"blob:{finding['blob']}", finding["match_sha256"])}
    assert ours <= finding_fingerprints(finding)
