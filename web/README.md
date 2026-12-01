# Web — moved

The Gossamer Web dashboard now ships as the standalone **`gossamer-web`**
package (assets only, owned by gossamer-suite):

- source: `packages/gossamer-web/gossamer_web/assets/` (dashboard.html + static/)
- install: `pip install gossamer-web` (or from `packages/gossamer-web/`)
- consume: `import gossamer_web; gossamer_web.WEB_DIR`

This keeps Web a single source owned by the suite, consumable by tools like
Ocelli without installing the suite CLI or any suite member.
