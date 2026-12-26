"""Registry contract — the single source of truth for suite tool wiring.
These tests lock the shape the CLI, aggregate, and Web depend on, so a
registry edit that breaks a consumer fails here first."""

from gossamer.registry import REGISTRY, installed_tools, missing_tools


def test_registry_contains_expected_tools():
    assert set(REGISTRY) == {"tokenwatch", "pipewatch", "vsac", "wyrm", "basemark"}


def test_audit_args_produce_json():
    """Every registered tool's audit_args must end in the flag that makes
    it emit the shared JSON envelope -- aggregate.py's contract."""
    for spec in REGISTRY.values():
        assert spec.audit_args, f"{spec.name} has no audit_args"
        assert "--json" in spec.audit_args, f"{spec.name} audit_args missing --json"


def test_id_prefixes_unique_and_uppercase():
    prefixes = [spec.id_prefix for spec in REGISTRY.values()]
    assert len(prefixes) == len(set(prefixes)), "duplicate id prefixes"
    for p in prefixes:
        assert p == p.upper() and p.endswith("-"), f"bad prefix format: {p!r}"


def test_tool_names_are_commands():
    """Suite name and PATH command are the same string for every member."""
    for spec in REGISTRY.values():
        assert spec.name == spec.command


def test_missing_tools_is_complement_of_installed():
    installed = {s.name for s in installed_tools()}
    missing = {s.name for s in missing_tools()}
    assert installed | missing == set(REGISTRY)
    assert installed & missing == set()


def test_repo_audit_defaults_true_and_wyrm_is_excluded():
    """CORE-12: wyrm's findings describe the host's wireless environment,
    not the repo under audit, so it must not poison a repo self-audit. It
    stays in the registry (status + `gossamer wyrm` passthrough)."""
    assert REGISTRY["wyrm"].repo_audit is False
    for name, spec in REGISTRY.items():
        if name != "wyrm":
            assert spec.repo_audit is True, name


def test_wyrm_categories_are_in_the_shared_taxonomy():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    cats = json.loads((root / "schema" / "categories.json").read_text())["categories"]
    used_by_wyrm = [c["slug"] for c in cats if "wyrm" in c.get("used_by", [])]
    assert "coverage-gap" in used_by_wyrm
