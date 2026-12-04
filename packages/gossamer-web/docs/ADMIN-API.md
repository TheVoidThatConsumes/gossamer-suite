# Web admin / setup contract

Web is static assets. It never proxies, stores, or fabricates control-plane
state. Every mutation is sent to Ocelli and only reported as saved after the
server confirms it.

This file records the shapes Web accepts, the server-side checks Web cannot
enforce, and the pieces the Ocelli integration still needs.

## Capability discovery

`GET /api/v1/system/capabilities`

```json
{
  "capabilities": {
    "api_version": "v1",
    "storage": { "backend": "sqlite", "available": true },
    "backup": {
      "local": true, "offsite": false,
      "targets": ["local", "usb", "smb", "s3"],
      "schedule": true, "restore": true
    },
    "seal": { "tpm2": false, "shamir": true },
    "identity": { "local": true, "oidc": false, "saml": false },
    "ha": false, "web": true, "geoip": false, "offline": true
  }
}
```

- A flat `{ "backup": ... }` payload is also accepted by the client.
- A 404/501 renders **“Ocelli control plane not available.”** A 401/403 renders
  **“Administrator access required.”** A network/5xx failure renders an explicit
  unreachable state. Unknown is never displayed as success.
- Standalone Web means `/tabs` is empty or absent. In that mode Web does not call
  any `/api/v1/admin/*` endpoint and does not render SIEM data.

## Identity

`GET /api/v1/admin/identity/users`

```json
{ "users": [
  { "id": "u1", "username": "admin", "display_name": "Admin",
    "email": "admin@example.invalid", "role": "admin",
    "enabled": true, "mfa": true, "last_login": "2026-12-04T08:30:00Z" }
] }
```

An array response, or `{ "data": [...] }`, is also accepted.

`PUT /api/v1/admin/identity/users`

```json
{
  "user": { "id": "u1", "username": "admin", "role": "analyst",
            "enabled": true, "password": "only-when-resetting" },
  "reauth": { "password": "current-admin-password", "otp": "123456" }
}
```

- The password and `reauth` values are read directly from the form and are not
  written to local storage, the URL, or the Web store.
- **The server must verify `reauth`** before applying a role, status, or password
  change. The browser is not a security boundary.
- A 404 renders “Identity API not available”; no account is shown as changed.

## Protection

`GET /api/v1/admin/protection` accepts either the flat contract or Ocelli's
current nested form:

```json
{
  "config": {
    "target": { "kind": "local", "path": "/var/lib/ocelli/backups" },
    "schedule": { "enabled": true, "at": "03:30" },
    "retention": { "daily": 14, "weekly": 8, "monthly": 12 },
    "offsite": { "configured": false, "kind": null }
  },
  "status": {
    "password_set": true, "repo_present": true, "snapshots": 2,
    "last_backup": "2026-12-03T03:30:00Z",
    "last_snapshot": "abc12345", "offsite": false
  },
  "snapshots": [
    { "id": "abc12345", "time": "2026-12-03T03:30:00Z",
      "hostname": "ocelli", "paths": ["/var/lib/ocelli"], "size": 18432000 }
  ],
  "warning": "Local backup only. Configure an off-site target."
}
```

Flat `{target, schedule, retention, status, snapshots}` is also accepted.
Restore points may be named `snapshots` or `restore_points`.

`PUT /api/v1/admin/protection` — flat `{target, schedule, retention, offsite}`.
Web tries PUT first and retries POST only on 404/405. A 400/401/403 is final and
is shown to the operator; no local “saved” state is set on failure.

`POST /api/v1/admin/protection/test` — `{target, schedule, retention, offsite}`.
Returns `{ok, message, latency_ms}` or `{job_id}`. If absent (404), Web says so
and does not fake a test result.

`POST /api/v1/admin/protection/backup` and `.../verify` — return `{job_id}` or
Ocelli's current `{id, state, progress, message}` job record.

`GET /api/v1/admin/jobs/{id}` — `{state, progress, message}`. `progress` may be
0–100 or 0–1. If this endpoint 404s twice, Web shows a clear “Job progress
unavailable” degraded state and stops polling; it never assumes success.

`POST /api/v1/admin/protection/restore` — `{snapshot, confirm, reauth}`.
`confirm` must be exactly `RESTORE`. The server must verify `reauth` and must
keep the restore staged rather than overwriting live data implicitly. Web also
requires an acknowledgement checkbox before enabling the button.

**Recovery kit.** Ocelli's current protection endpoint does not return a kit.
Web supports a one-time kit in the GET response:

```json
{ "recovery_kit": { "id": "kit1", "codes": ["AAAA-BBBB"], "created": "..." } }
```

and an explicit `POST /api/v1/admin/protection/recovery-kit` that returns the
same object only once. Web never invents kit material. A 404 is rendered as
“Recovery kit endpoint is not available in this control plane.”

**Off-site.** `offsite: false` is rendered amber as “absent”. A local target is
never displayed as off-site. The control plane remains authoritative; saving
an intent checkbox does not change the reported state.

## Setup

`GET /api/v1/system/setup`

```json
{ "complete": false, "steps": [
  { "id": "system", "state": "complete" },
  { "id": "admin", "state": "pending" },
  { "id": "tls", "state": "complete" },
  { "id": "data", "state": "complete" },
  { "id": "protection", "state": "optional" }
] }
```

`POST /api/v1/system/setup`

```json
{ "admin_username": "admin", "password": "at-least-12-characters" }
```

This is the current in-tree bootstrap contract. It returns the new setup state;
409 means setup is already complete. Web does not send network, TLS, retention,
or protection fields to this endpoint. Network/TLS and data/protection remain
review stages with safe defaults and links to Settings; Web does not pretend to
apply them.

The wizard persists only `{step, admin_username, skipped}` in local storage. It
never persists a password. It resumes from the first incomplete server step or
the local draft, whichever is further along, and every optional step can be
skipped. A missing setup endpoint leaves Supply Chain available and does not
create an administrator.

## What the Ocelli integration must add/serve

1. Serve this package's assets and route `/headless` to `headless.html` (or the
   equivalent Ocelli-native fallback). The page is self-contained and does not
   require the Web modules or fonts.
2. Route `PUT /api/v1/admin/protection` (the in-tree server currently only wires
   the POST handler for the same path).
3. Add `POST /api/v1/admin/protection/test` and
   `POST /api/v1/admin/protection/recovery-kit` implementations, or keep
   returning 404 so Web shows the explicit unavailable state.
4. Add `GET/PUT /api/v1/admin/identity/users` with server-side `reauth`
   validation.
5. Have the restore handler verify `reauth` in addition to the exact `RESTORE`
   confirmation phrase.
6. Keep `/api/v1/system/capabilities`, `/api/v1/system/setup`, `/health`, and
   `/tabs` reachable without the full Web dashboard for headless/standalone
   operation.
