# Web — Gossamer dashboard

Modular ES-module frontend (Kibana/Wazuh-style layout). This is the **canonical
Web** (belongs to gossamer-suite). Ocelli consumes it (reads this `web/` dir) to
visualize its SIEM findings in its own tab; the suite uses it for Supply Chain.

## Structure

```
web/
  dashboard.html            thin shell (topbar, side nav, #app, flyout)
  static/
    main.js                 bootstrap: router + store + api + views
    api.js                  /api/search, /api/objects, /api/fields, /api/cases, /api/report, /stream
    store.js                observable state (single source of truth)
    router.js               URL hash sections (#/overview, #/alerts, #/cases, …)
    components.js           render primitives (stat, panel, bars, donut, radial,
                            stacked histogram, world map, badges)
    views/siem.js           aggregates -> KPIs/charts/map/table
    views/cases.js          grouped alerts (cases) + timeline
    views/supply.js         Gossamer-suite findings (per-tool sections)
    styles.css              neutral Kibana/OpenCTI dark theme
    worldgeo.json           Natural Earth 110m country geometry
```

## Running

These are ES modules and call the Ocelli REST API, so they must be **served**
over HTTP (not opened as `file://`):

- **With Ocelli** (full SIEM): `ocelli up` → `http://127.0.0.1:8443/` — SIEM,
  cases, reports, field picker all work.
- **Standalone static server** rooted at `web/`: `python -m http.server -d web 8080`
  → the **Supply Chain** tab works (load a `gossamer audit --json` report or
  `GossamerWeb.load(obj)`); the SIEM tab shows offline (no `/api`).

## Supply Chain data — what it ingests

The Supply Chain tab accepts any of:

| Input | Shape |
|---|---|
| `gossamer audit --json` | aggregate report (`suite: "gossamer"`) |
| a single tool's `--json` | finding-envelope (`tool: "tokenwatch"`, …) |
| a list of the above | `[{...tool...}, {...tool...}]` — merged |
| a bare findings array | `[{id,severity,…}, …]` |

Load via **Load report** (multi-select supported), drag-and-drop, or
programmatically from another suite tool:

```js
GossamerWeb.load(report);      // aggregate / envelope / array / findings[]
GossamerWeb.show("siem" | "sc");
```

Findings are split by **id prefix** (`TW-`, `PW-`, `VS-`, `ML-`, `OC-`) into
per-tool sections that appear/disappear with what's present.

### Per-tool sections are distinct, not generic

Each section is customized from the envelope fields the tools already emit:

| Tool | Distinctive panels |
|---|---|
| **tokenwatch** | severity · **layer (pattern vs entropy)** · **secret type** · **top files** |
| **pipewatch** | severity · **check type** · **workflow file** |
| **vsac** | severity · **package** · **ecosystem** |
| other | severity · category |

These now read **native fields the tools emit in the envelope** (schema allows
`additionalProperties`): tokenwatch `layer`/`secret_type`/`file`/`line`/`commit`;
pipewatch `workflow`/`step`; vsac `package`/`version`/`ecosystem`/`cve`/`fixed`.
Web falls back to parsing `id`/`location`/`evidence` when a native field is absent.

### Gate (Gossamer rule)

The gate is **FAIL** if any `CRITICAL`/`HIGH` finding exists **or** any finding
is `non_scored` (fail-closed — a `coverage-gap`/declined-manifest means
evaluation didn't really happen). This mirrors `aggregate.gate_passed()`.
Coverage gaps (`tools_missing`) and tool errors (`errors`) are surfaced as
warnings, never silent.

## SIEM tab

Fetches `GET /events` and subscribes to `GET /stream` (SSE) from the Ocelli
server it is served by (same-origin). When opened standalone (file://), the
SIEM tab shows empty/connection state; the Supply Chain tab still works offline.

## Inputs it does **not** take

- No log schema is exposed as the interface (per SIEM design guidance).
- No CORS by default; same-origin.
- No file is ever uploaded anywhere — parsing is local.

## Design

Styled to match **Elastic EUI (the \`elastic/eui\` design system, \`eui-theme-borealis\`)** using its exact tokens: font `'Inter', -apple-system, …`; dark `colorMode` palette — page `#050F21` (PlainDark), panels `#111C2C` (Shade140), borders `#2B394F`/`#243147`, text `#B4C1D5`/headings `#E3E8F2`/subdued `#98A8C3`; primary `#61A2FF`, accent `#EE72A6`, accentSecondary `#00BDA0`, success `#24C292`, warning `#FACB3D`, danger `#F6726A`; severity from EUI danger/risk/warning/success. Kibana-style shell (icon rail, breadcrumb-free "Web"), rank-by-risk, loud gate, drill-down, CSV + print.
