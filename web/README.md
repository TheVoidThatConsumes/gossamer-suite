# Web — Gossamer findings dashboard

Renders `gossamer audit --json` output as a findings table, severity
breakdown, and CI gate readout. See `../DECISIONS.md` for the full design
rationale.

## Usage

Open `dashboard.html` directly in a browser — no build step, no install,
no server. Drop in a `gossamer audit --json` file, paste its contents, or
click "Load sample" to see it with synthetic data.

```bash
gossamer audit --json > audit.json
# then open dashboard.html and load audit.json
```

Nothing is sent anywhere. This mode (the default) renders one run and
keeps no state between loads.

## History tracking (opt-in, Phase 2)

Checking "Track history" in the load panel turns on local, in-browser
persistence via [sql.js](https://github.com/sql-js/sql.js) (SQLite
compiled to WebAssembly). Every report you load while this is on gets
recorded into an in-memory SQLite database, keyed on `(finding_id,
location)` for identity across runs.

This is genuinely opt-in and explicit:
- sql.js is never fetched unless you check the box.
- The database only exists in the browser tab's memory. Nothing persists
  across sessions unless you click "Save history file," which downloads a
  real `.sqlite` file you can inspect, back up, or hand back to the tool
  next time via "Load existing history file…".
- Deliberately **not** using the File System Access API, even though it
  would remove the manual save/load step — it can grant a directory handle
  Web could write to on every future page load without further action,
  which is a much quieter break of "stateless by default" than an
  explicit Save button.

### Known limitations

- **History files grow unbounded.** Each recorded run stores the full
  finding blob (`finding_json`), not deltas — there's no pruning or
  compaction. A history file tracked over months of daily runs will keep
  every full finding from every run indefinitely. Fine for now since
  there's no trend UI yet to make growth visible or costly; worth
  revisiting once Phase 3 (trend charts) exists and this file is actually
  being read back regularly, not just written to.

- **`run_timestamp` uniqueness is an implicit dependency on
  `aggregate.py`.** The history table's identity constraint is
  `UNIQUE(finding_id, location, run_timestamp)`, where `run_timestamp`
  comes straight from the aggregate report's top-level `timestamp` field.
  This holds today because `aggregate()` sets it exactly once per
  invocation via `datetime.now(timezone.utc).isoformat()`. If aggregate.py
  ever changes to re-serve a cached report without generating a fresh
  timestamp, two distinct runs could collide and the second run's
  findings would silently fail to record (`INSERT OR IGNORE` swallows the
  conflict rather than erroring). Not a problem as things stand — just a
  coupling Web has on that specific `aggregate.py` behavior, worth
  checking if that function's timestamp semantics ever change.

## Schema

Consumes `../schema/aggregate-report.schema.json` (the suite-level merged
report `gossamer audit --json` emits), which in turn `$ref`s
`../schema/finding-envelope.schema.json` for individual finding shape.
Per-finding tool attribution is derived from the `id` prefix (see
`ID_PREFIX_MAP` in `dashboard.html`), mirrored from `gossamer/registry.py`'s
`ToolSpec.id_prefix` — kept in sync manually, since Web has no runtime
import of `registry.py` or any other suite tool.

## Build sequence status

1. ✅ Stateless dashboard — findings table, severity breakdown, CI gate
2. ✅ Local SQLite persistence (opt-in), finding-identity tracking across runs
3. ⏳ Trend charts, score history, "movers" panel — blocked on VSac's
   digest mode existing and producing `risk_score`/`threat_intel_updated_at`
4. ⏳ Drill-down detail via the shared verify-then-trust chain