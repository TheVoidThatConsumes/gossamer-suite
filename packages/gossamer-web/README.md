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

```python
import gossamer_web
print(gossamer_web.WEB_DIR)  # .../gossamer_web/assets
```
