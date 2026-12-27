# gossamer-web

Static assets for the Gossamer Web dashboard (`dashboard.html` + `static/`). Assets-only package with no CLI or dependencies; supports Python 3.9+ for consumers that do not need the suite CLI.

```python
import gossamer_web
print(gossamer_web.WEB_DIR)  # .../gossamer_web/assets
```

The dashboard is a tab-based skeleton with independent consumers: the supply-chain views ship with this package, and the SIEM tab is registered by Ocelli when present. See [`docs/ADMIN-API.md`](docs/ADMIN-API.md) for server-side integration shapes.
