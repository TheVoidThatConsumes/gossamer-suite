# gossamer-web

Static assets for the **Gossamer Web** dashboard (dashboard.html + static/).
Data-only package: no CLI, no dependencies, no suite members.

Web belongs to gossamer-suite. Other tools (e.g. Ocelli) depend on
`gossamer-web` to serve the UI without installing the suite wrapper or tools.

## Tab model

Web is a **skeleton with independent consumers**, not one dashboard with one
shared sidebar:

| Tab | Consumer | Sidebar sections |
|---|---|---|
| SIEM | Ocelli (registered via `GET /tabs`) | Overview · Alerts · Cases · Events · Network · Threat hunting · MITRE ATT&CK · Settings & health |
| Supply Chain | gossamer-suite reports | Overview · Reports · Findings · Dependencies |

Switching tabs swaps the sidebar and section set; sections from one consumer
never appear in the other. The SIEM tab is hidden when Ocelli does not register
it (`/tabs` empty), so Web does not fabricate a SIEM. The Supply Chain consumer
ships with this package and can render uploaded/stored reports even when no
suite tool is installed.

## Control surface

When Ocelli is present, Web also serves `#/setup` and Settings
(`#/settings`): identity, retention, sensors, protection, system state, and
danger-zone controls. These pages are capability-gated and render explicit
unavailable/degraded states for missing endpoints; they never show an
optimistic empty success.

- `#/setup` — resumable five-stage bootstrap wizard (system check, admin
  identity, network/TLS, data/protection, review). Network/TLS and
  data/protection are optional review stages; the current Ocelli setup API only
  writes the bootstrap administrator.
- `#/settings/protection` — target configuration, test/backup/verify jobs,
  staged restore with typed confirmation and re-auth fields, restore points,
  off-site/RPO status, and one-time recovery-kit handling.
- `#/headless` and `headless.html` — minimal status/setup fallback that does not
  load the Web dashboard. `headless.html` is self-contained (inline CSS, no
  external assets, no admin calls) and can be served by Ocelli when Web is not
  installed.

The server-side shapes and remaining integration work are documented in
[`docs/ADMIN-API.md`](docs/ADMIN-API.md).

```python
import gossamer_web
print(gossamer_web.WEB_DIR)  # .../gossamer_web/assets
```
