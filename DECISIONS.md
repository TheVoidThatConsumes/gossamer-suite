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