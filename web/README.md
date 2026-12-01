# Web — Gossamer dashboard

Gossamer Web is a **single dashboard skeleton** with **two tabs**:

- **SIEM** — live security events from an Ocelli server (`/events`, `/stream`).
- **Supply Chain** — findings from the Gossamer suite, split into **per-tool
  collapsible sections** (`tokenwatch`, `pipewatch`, `vsac`, `molt`).

It is one lightweight, dependency-free HTML file. No build step, no external
fonts/assets, nothing is sent anywhere (offline-first). It is **bundled** with
the tools that need it; a tool without Web gets no tab, and tools that ship Web
contribute their tab(s).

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

Dark SOC styling following Kibana/Grafana/Elastic conventions: Inter/system
sans, 13px, flat surfaces, 4px radii; severity palette (`#f2495c` critical,
`#ff9830` high, `#fade2a` medium, `#73bf69` low, `#5794f2` info). Rank by risk;
gate and coverage are loud; drill-down (summary → rows → detail) is continuous;
CSV export + print styles for reports.
