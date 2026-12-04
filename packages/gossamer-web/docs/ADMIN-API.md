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

### Delete and MFA operations

Web sends the administrator re-authentication proof in the JSON body:

| Operation | Request | Body |
|---|---|---|
| Delete user | `DELETE /api/v1/admin/identity/users/{username}` | `{"reauth": {"password": "...", "otp": "..."}}` |
| Enrol TOTP | `POST /api/v1/admin/identity/users/{username}/mfa/enable` | same |
| Disable TOTP | `POST /api/v1/admin/identity/users/{username}/mfa/disable` | same |
| Rotate recovery codes | `POST /api/v1/admin/identity/users/{username}/mfa/recovery` | same |

Every action requires a typed, case-sensitive confirmation phrase in Web
(`DELETE <user>`, `ENABLE MFA <user>`, `DISABLE MFA <user>`, `RESET MFA <user>`)
plus the re-authentication fields. The server is still authoritative and must
verify the re-auth itself. A 401/403 is displayed inline as a step-up or
administrator failure; a 404/501 is displayed as an unavailable endpoint. Web
never reports success for a failed response.

The MFA enable and recovery-rotation responses are normalised from any of these
shapes:

```json
{ "secret": "BASE32", "provisioning_uri": "otpauth://totp/...",
  "recovery_codes": ["AAAA-BBBB", "CCCC-DDDD"] }
```

```json
{ "mfa": { "shared_secret": "BASE32", "otpauth_url": "otpauth://totp/...",
           "backup_codes": ["..."] } }
```

Web renders the secret, provisioning URI, and recovery codes exactly once. When
the dialog closes or is acknowledged, that material is removed from the DOM; it
is never put in the Web store, local storage, a URL, or a toast. If the server
returns success with no one-time material, Web says so instead of fabricating a
secret. A missing provisioning URI is derived locally from the secret for
display only and labelled as derived.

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
and does not fake a test result. A test request never contains a password or
secret key; it uses credentials already held by the control plane.

### SMB / S3 target contract

The non-secret target config accepted by `PUT /api/v1/admin/protection` is:

```json
{
  "target": {
    "kind": "s3",
    "endpoint": "s3.example.invalid",
    "bucket": "ocelli-backups",
    "region": "us-east-1",
    "prefix": "ocelli/",
    "access_key_id": "not-a-secret",
    "version": "v4",
    "tls": true,
    "object_lock": false
  }
}
```

SMB uses `host`, `share`, `path`, `username`, `domain`, `version` (`auto`,
`3.1.1`, `3.0`, `2.1`) and `tls`. S3 uses the fields above. `access_key_id` is
not a secret and may be read back. The secret access key and SMB password are
write-only and never appear in this payload.

Web displays transport and protocol indicators only from what the control plane
reports (`tls`/`encrypted`, `version`/`smb_version`/`signature_version`,
`object_lock`). “Not reported” is shown as unknown, never as protected. An
unknown SMB 2.x or S3 v2 indicator is shown as a warning.

### Write-only credentials

`POST /api/v1/admin/protection/credentials`

```json
{
  "kind": "s3",
  "credentials": { "secret_key": "write-only-secret" },
  "reauth": { "password": "current-admin-password", "otp": "123456" }
}
```

- For SMB, `kind` is `smb` and `credentials` is `{"password": "..."}`. For S3,
  `kind` is `s3` and `credentials` is `{"secret_key": "..."}`. The access key ID
  belongs to the non-secret config above.
- Web sends credentials only through this endpoint, only when the operator
  submits the credentials form, and only with a fresh re-authentication proof.
  The values are never prefilled, echoed in a response, placed in a URL, sent to
  the test endpoint, or written to local storage.
- On success Web clears the secret and re-auth fields from the page. A blank
  secret is never sent and never erases a stored credential.
- A 404/501 renders an explicit degraded state and leaves the local-only warning
  in force. A 401/403 is shown as a step-up or administrator failure.
- If the endpoint is absent, the page does not fake a stored credential or a
  green off-site state.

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
never displayed as off-site. The control plane remains authoritative; Web sends
only an `intended` flag and target kind, never a client-asserted `configured`
value, so saving intent cannot turn the off-site indicator green. Only a
server-reported configured target does that.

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
or protection fields to this endpoint. The administrator bootstrap call is
unchanged.

### Optional setup draft

`GET /api/v1/system/setup/draft` and `PUT /api/v1/system/setup/draft` are
optional. Web accepts a flat draft or a `{ "draft": { ... } }` envelope and uses
this shape:

```json
{
  "tls": {
    "enabled": true,
    "mode": "existing",
    "hostname": "ocelli.example.invalid",
    "listen_host": "127.0.0.1",
    "port": 443,
    "cert_path": "/etc/ocelli/tls/server.crt"
  },
  "data": {
    "retention_days": 30,
    "storage_backend": "sqlite"
  },
  "protection": {
    "enabled": false,
    "offsite_kind": "none",
    "offsite_endpoint": "",
    "offsite_bucket": "",
    "offsite_region": "",
    "offsite_path": ""
  }
}
```

- PUT sends non-secret fields only. Web recursively strips password, secret,
  token, credential, API-key, private-key, and PEM-private-key material before
  sending. No password, private key, or credential is ever put in the draft.
- The Network & TLS and Data & protection stages are editable drafts when the
  endpoint is available. The UI says **“draft saved, not applied”** and never
  implies that a listener was bound, a certificate loaded, retention changed, or
  a protection target configured.
- A 404/501 on the draft endpoint leaves both stages review-only with an explicit
  unavailable callout. The rest of setup (including administrator bootstrap)
  still works. A 401/403 is shown as a step-up/administrator failure.
- Skipping an optional stage writes only the existing local `{step,
  admin_username, skipped}` resume marker. It never writes a server draft and
  never reports the stage as complete.
- The setup wizard persists only `{step, admin_username, skipped}` in local
  storage. It never persists a password or a setup draft secret.

## Live cutover (maintenance only)

- `GET /api/v1/admin/protection/live-restore` returns the durable cutover
  result, maintenance flag, helper availability, and verification summary.
- `POST /api/v1/admin/protection/live-restore/preflight` with `{snapshot}` runs
  read-only checks and returns `{ok, checks}`.
- `POST /api/v1/admin/protection/live-restore` with
  `{snapshot, confirm: "LIVE-RESTORE", reauth}` starts the allowlisted helper.
  A session created in the last five minutes or local password/OTP step-up is
  required. The response is `202`; the service may stop and restart during the
  cutover, so the page reloads the durable result afterward.
- The helper takes a safety dump, restores into a side database, verifies row
  security/grants, renames databases, and rolls back on failure. The previous
  database is retained as `ocelli_pre_live_<stamp>`.
- `GET /api/v1/system/maintenance` and the headless
  `ocelli maintenance on|off|status` command expose the durable flag.

## Ocelli integration status

The current Ocelli build implements the contracts above: `PUT`/`POST`
protection, connection test, write-only credentials, one-time recovery-kit
download, identity delete/MFA, server-side step-up, durable jobs, and
`GET/PUT/DELETE /api/v1/system/setup/draft`. SMB connection testing still
requires an OS-mounted share and returns 501 with an explicit message; off-site
state remains amber until the control plane reports a real configured target.
The Web keeps its 404/501 fallbacks so it remains usable with older or
headless-only Ocelli builds.
