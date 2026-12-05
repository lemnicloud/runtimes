---
name: use-runtime-pocketid
description: Pocket ID, passkey OIDC provider.
---

# Pocket ID runtime (application)

## What it is
- Ready-made application, Pocket ID 2.19.3 (OpenID Connect and OAuth 2.0 provider using passkeys), binary `/usr/local/bin/pocket-id`, entrypoint `angelcloud-pocketid` (it just execs `pocket-id`). Runs as UID 1000 (user `pocket-id`).
- **Public web service**, default port 1411. On-demand eligible. Not private. No repository, build script, or editor code.
- **Volume** at mount path `data` (`/srv/data`) required for persistence (one cell).
- Preset environment: `TRUST_PROXY=true` (the platform proxy is the only way in), `UPLOAD_PATH=/srv/data/uploads`.
- Required variables (declared by the runtime):
  - `ENCRYPTION_KEY`: secret and **immutable**, set it before the first deploy; it cannot be changed later. At least 16 bytes. Generate with `openssl rand -base64 32` on the client side, store as secret, and never print it.
  - `DB_CONNECTION_STRING`: default `/srv/data/pocket-id.db` (an embedded database file on the volume). For PostgreSQL, set a `postgresql://` or `postgres://` URL (as a secret since it has credentials) pointing at a `postgresql` service on the same private network. Back that service up as well.
- Env reference: https://pocket-id.org/docs/configuration/environment-variables

## Important variables to set before first use
| Variable | Meaning |
| --- | --- |
| `APP_URL` | Public address, such as `https://id.example.com`, no path. Passkeys are bound to this domain, so set it before anyone registers. |
| `INTERNAL_APP_URL` | Base for token, userinfo, introspection and JWKS endpoints in discovery when apps reach it at a different address than browsers (defaults to `APP_URL`) |
| `LOG_LEVEL` | `debug`, `info` (default), `warn`, `error` |
| `ALLOW_USER_SIGNUPS` | `disabled` (default), `withToken`, or `open` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD` (secret), `SMTP_TLS` (`none`, `starttls`, `tls`) | mail |
| `EMAIL_VERIFICATION_ENABLED` | `false` by default |
| `UI_CONFIG_DISABLED` | `true` makes the UI settings read-only so the variables above rule; booleans must be exactly `true` or `false`, and an empty value counts as set, so leave unused ones out |

Changing the environment of a running service redeploys it automatically.

## First-run sequence (setup order)
1. Create the service, set `ENCRYPTION_KEY` (secret) and `APP_URL` (the intended public origin; `service show id` includes the `url`), attach the volume at `data`, and deploy. For a service named `id`:
```json
["env", "set", "id", "ENCRYPTION_KEY=<generated key>", "APP_URL=https://id.example.com", "--secret", "ENCRYPTION_KEY"]
["volume", "create", "id-data", "--service", "id", "--mount", "data", "--size", "<MB>"]
```
2. `action list id` shows the setup order: `setup.open`.
3. `setup.open` ("Finish setting up Pocket ID") is instructions with link path `/setup`; there is nothing to run. Build `https://<public host>/setup` and give it to the user so they create the first administrator inside Pocket ID (with a passkey). The service has no password actions. Mark the step done once the user confirms they can open it.
4. If the service has no public hostname yet, say so and leave the path for later.

There are no tables or forms; `setup.open` stays listed afterwards.

## Connecting
- Browser sign in uses the public URL (must match `APP_URL`).
- Services on the same private network can use `<service>.<network>.internal:1411`; set `INTERNAL_APP_URL` if their discovery base must differ.

## Day 2
- Backups: snapshot the volume (`snapshot create <volume> <name>`; database file and uploads). With PostgreSQL, snapshot that service too.
- Logs: `service logs <service>`. Raise `LOG_LEVEL` for debugging (`env set <service> LOG_LEVEL=debug`).
- To change `ENCRYPTION_KEY` you must create a new service.
