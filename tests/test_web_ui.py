"""Lightweight guards for the static Web UI.

These tests do not need npm packages or a browser:
  * `node --check` parses every ES module.
  * a source scan keeps the offline promise (no CDN/font/script URLs).
  * a few structural checks pin the settings/control-plane entry points.
  * Node's built-in test runner exercises the DOM-free helpers.

If Node is not installed the JS-specific checks are skipped, so the Python
test suite still works in a minimal environment.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "packages" / "gossamer-web" / "gossamer_web" / "assets"
STATIC = ASSETS / "static"
NODE = shutil.which("node")


def js_files() -> list[Path]:
    return sorted(STATIC.rglob("*.js"))


def test_expected_control_surface_files_exist():
    for rel in [
        "static/lib/format.js",
        "static/views/settings.js",
        "static/views/protection.js",
        "static/views/setup.js",
        "static/views/headless.js",
        "static/headless.js",
        "static/views/status.js",
        "headless.html",
    ]:
        assert (ASSETS / rel).is_file(), rel


def test_settings_entrypoint_is_wired():
    main = (STATIC / "main.js").read_text()
    router = (STATIC / "router.js").read_text()
    settings = (STATIC / "views" / "settings.js").read_text()
    assert "renderSettings" in main
    assert "loadSettings" in main
    assert "wireSettings" in main
    assert "settingsSub" in main
    assert "currentSub" in router
    assert "#/settings/identity" in settings or 'href="#/settings/' in settings


def test_settings_no_longer_advertises_file_managed_cli_steps():
    status = (STATIC / "views" / "status.js").read_text()
    for stale in ["file-managed", "systemctl", "ocelli user add", "ocelli geoip fetch"]:
        assert stale not in status


def test_capability_fallback_copy_is_explicit():
    settings = (STATIC / "views" / "settings.js").read_text()
    api = (STATIC / "api.js").read_text()
    assert "Ocelli control plane not available" in settings
    assert "/api/v1/system/capabilities" in api
    assert "identitySaveUser" in api


def test_protection_contract_paths_and_states():
    api = (STATIC / "api.js").read_text()
    protection = (STATIC / "views" / "protection.js").read_text()
    for path in [
        "/api/v1/admin/protection",
        "/api/v1/admin/protection/test",
        "/api/v1/admin/protection/backup",
        "/api/v1/admin/protection/verify",
        "/api/v1/admin/protection/restore",
        "/api/v1/admin/jobs/",
    ]:
        assert path in api, path
    assert "RESTORE" in protection
    assert "Job progress unavailable" in protection
    assert "off-site: absent" in protection
    assert "recovery" in protection.lower()
    assert "RPO" in protection


def test_identity_management_contract_and_secret_handling():
    api = (STATIC / "api.js").read_text()
    settings = (STATIC / "views" / "settings.js").read_text()
    for path in [
        "/api/v1/admin/identity/users/",
        "/mfa/enable",
        "/mfa/disable",
        "/mfa/recovery",
    ]:
        assert path in api, path
    for name in ["identityDeleteUser", "identityEnableMfa",
                 "identityDisableMfa", "identityResetRecoveryCodes"]:
        assert name in api, name
    for phrase in ["DELETE ", "ENABLE MFA ", "DISABLE MFA ", "RESET MFA "]:
        assert phrase in settings, phrase
    assert "Step-up verification failed" in settings
    assert "Re-authenticate as administrator" in settings
    assert "shown once" in settings.lower()
    assert "localStorage" not in settings


def test_protection_credentials_are_write_only_and_offsite_stays_amber():
    api = (STATIC / "api.js").read_text()
    protection = (STATIC / "views" / "protection.js").read_text()
    assert "/api/v1/admin/protection/credentials" in api
    assert "storeProtectionCredentials" in api
    assert "targetS3SecretKey" in protection
    assert "targetSmbPassword" in protection
    assert "targetS3AccessKey" in protection
    assert "access_key_id" in protection
    assert "object_lock" in protection
    assert "testProtection" in protection
    assert "off-site: absent" in protection
    assert "local-only" in protection.lower()
    assert "localStorage" not in protection
    # Off-site state is server-reported, never asserted by a client checkbox.
    assert "configured: checked" not in protection
    assert "Credential endpoint is not available" in protection


def test_setup_draft_contract_is_non_secret_and_not_applied():
    api = (STATIC / "api.js").read_text()
    setup = (STATIC / "views" / "setup.js").read_text()
    assert "/api/v1/system/setup/draft" in api
    assert "setupDraft" in api and "saveSetupDraft" in api
    assert "setupDraft" in setup
    assert "sanitizeSetupDraft" in setup
    assert "draft saved, not applied" in setup.lower()
    assert "review-only" in setup.lower()
    assert "POST /api/v1/system/setup" in setup
    assert "setupAdmin" in api
    assert "setupDraftPassword" not in setup
    assert re.search(r"localStorage\.setItem\([^;]*(password|secret|token|private)", setup, re.I) is None


def test_setup_wizard_contract_and_standalone_guards():
    main = (STATIC / "main.js").read_text()
    setup = (STATIC / "views" / "setup.js").read_text()
    api = (STATIC / "api.js").read_text()
    router = (STATIC / "router.js").read_text()

    assert "renderSetup" in main and "loadSetup" in main
    assert "tabsProbe" in main and "tabsProbe" in api
    assert "'setup'" in router and "'headless'" in router
    assert "/api/v1/system/setup" in api
    assert "admin_username" in api
    assert "setupAdmin" in api

    for stage in ["System check", "Admin identity", "Network & TLS",
                  "Data & protection", "Review & finish"]:
        assert stage in setup, stage
    assert "Skip optional step" in setup
    assert "resume" in setup.lower()

    # The wizard may persist a username and step, but never a password.
    assert re.search(r"localStorage\.setItem\([^;]*password", setup, re.I) is None
    assert "Password" in setup


def test_headless_fallback_is_self_contained_and_read_only():
    html = (ASSETS / "headless.html").read_text()
    js = (STATIC / "headless.js").read_text()
    assert "/static/headless.js" in html
    assert "running without the Web dashboard" in html
    assert "/api/v1/system/setup" in html
    assert "/health" in js
    assert "/api/v1/system/capabilities" in js
    assert "/api/v1/admin" not in js
    assert "https://" not in html and "http://" not in html


def test_dashboard_has_live_region_and_dialog_root():
    html = (ASSETS / "dashboard.html").read_text()
    assert 'id="toastRegion"' in html
    assert 'aria-live="polite"' in html
    assert 'id="dialogRoot"' in html


def test_supply_chain_views_escape_server_values():
    supply = (STATIC / "views" / "supply.js").read_text()
    reports = (STATIC / "views" / "reports.js").read_text()
    overview = (STATIC / "views" / "sc_overview.js").read_text()
    dependencies = (STATIC / "views" / "dependencies.js").read_text()

    # Server/imported values must never be interpolated raw into attributes.
    assert 'data-report-load="${r.id}"' not in supply
    assert 'data-report-load="${C.esc(r.id)}"' in supply
    assert 'data-report-load="${r.id}"' not in reports
    assert 'data-report-del="${r.id}"' not in reports
    assert 'data-report-load="${C.esc(r.id)}"' in reports
    assert 'data-report-del="${C.esc(r.id)}"' in reports
    assert 'data-report-load="${latest.id}"' not in overview
    assert 'data-report-load="${C.esc(latest.id)}"' in overview
    assert '<option value="${r.id}"' not in dependencies
    assert '<option value="${C.esc(r.id)}"' in dependencies
    # CORE-26: SBOM-diff fields are server data too.
    assert "${x.direction}" not in dependencies
    assert "${C.esc(x.direction)}" in dependencies


def test_supply_chain_views_guard_non_array_findings_and_numeric_ids():
    supply = (STATIC / "views" / "supply.js").read_text()
    dependencies = (STATIC / "views" / "dependencies.js").read_text()
    # A numeric finding id used to crash supply.js on `.split`.
    assert "String(f.id" in supply
    assert "Array.isArray(rep.findings)" in supply
    assert "Array.isArray(rep.findings)" in dependencies
    assert "Array.isArray(rep.dependencies)" in dependencies
    assert "String(d.name || d.package" in dependencies


def test_import_shape_guard_is_wired_before_loading():
    main = (STATIC / "main.js").read_text()
    assert "reportShapeErrors" in main
    assert "guardImportedReport" in main
    assert main.index("objs.forEach(guardImportedReport)") < main.index("window.GossamerWeb.load")


def test_no_external_runtime_dependencies():
    """The suite is fully offline: no CDN scripts, fonts, styles, or fetches."""
    allowed = re.compile(r"^https?://www\.w3\.org/")
    offenders: list[str] = []
    for path in [*STATIC.rglob("*.js"), *STATIC.rglob("*.css"),
                 *ASSETS.glob("*.html")]:
        text = path.read_text()
        for match in re.finditer(r"https?://[^\s'\"<>]+", text):
            if not allowed.match(match.group(0)):
                offenders.append(f"{path.relative_to(ASSETS)}: {match.group(0)}")
        if re.search(r"@import\s+url\(\s*['\"]?https?://", text):
            offenders.append(f"{path.relative_to(ASSETS)}: external @import")
    assert not offenders, "external runtime dependencies found:\n" + "\n".join(offenders)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_every_es_module_parses():
    for path in js_files():
        result = subprocess.run(
            [NODE, "--check", str(path)],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0, f"{path.relative_to(ROOT)}: {result.stderr}"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_dom_free_helpers_with_node_test_runner():
    result = subprocess.run(
        [NODE, "--test", "packages/gossamer-web/tests/ui_logic.test.mjs"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
