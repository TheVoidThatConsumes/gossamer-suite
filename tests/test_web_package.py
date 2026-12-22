"""The `gossamer-web-ui` package ships the Web assets and nothing else."""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packages" / "gossamer-web"
ASSETS = PKG / "gossamer_web" / "assets"

EXPECTED = [
    "dashboard.html",
    "static/main.js",
    "static/api.js",
    "static/store.js",
    "static/router.js",
    "static/components.js",
    "static/lib/format.js",
    "static/styles.css",
    "static/worldgeo.json",
    "static/views/siem.js",
    "static/views/supply.js",
    "static/views/cases.js",
    "static/views/settings.js",
    "static/views/protection.js",
    "static/views/setup.js",
    "static/views/headless.js",
    "static/headless.js",
    "headless.html",
]


def test_web_assets_are_present():
    for rel in EXPECTED:
        assert (ASSETS / rel).is_file(), rel


def test_dashboard_loads_the_module_entrypoint():
    html = (ASSETS / "dashboard.html").read_text()
    assert "/static/main.js" in html
    assert "/static/styles.css" in html


def test_worldgeo_is_valid_geometry():
    countries = json.loads((ASSETS / "static" / "worldgeo.json").read_text())
    assert isinstance(countries, list) and countries
    first = countries[0]
    assert {"iso", "name", "c", "g"} <= set(first)
    assert first["g"]


def test_package_is_assets_only():
    meta = tomllib.loads((PKG / "pyproject.toml").read_text())["project"]
    assert meta["name"] == "gossamer-web-ui"
    assert "dependencies" not in meta
    assert "scripts" not in meta
