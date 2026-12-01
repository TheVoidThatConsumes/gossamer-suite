# gossamer-web

Static assets for the **Gossamer Web** dashboard (dashboard.html + static/).
Data-only package: no CLI, no dependencies, no suite members.

Web belongs to gossamer-suite. Other tools (e.g. Ocelli) depend on
`gossamer-web` to serve the UI without installing the suite wrapper or tools.

```python
import gossamer_web
print(gossamer_web.WEB_DIR)  # .../gossamer_web/assets
```
