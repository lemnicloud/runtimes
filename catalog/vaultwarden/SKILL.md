---
name: use-runtime-vaultwarden
description: Vaultwarden, Bitwarden compatible.
---

# Vaultwarden runtime (application)

## What it is
- Ready-made application, Vaultwarden 1.37.5 (unofficial Bitwarden compatible server) with the web vault, binary `/usr/local/bin/vaultwarden`, entrypoint `angelcloud-vaultwarden`. Runs as UID 1000 (user `vaultwarden`).
- **Public web service**, default port 8080 (the script sets `ROCKET_PORT` from `PORT`, `ROCKET_ADDRESS=0.0.0.0`). On-demand eligible. Not private.
- **Volume** at mount path `data` (`/srv/data`), required, one cell.
- **No actions and no setup order**: `action list` returns an error for this runtime, and that is expected. Setup happens in the application itself.
- Preset environment: `DATA_FOLDER=/srv/data`, `IP_HEADER=X-Real-IP`, `WEB_VAULT_FOLDER=/usr/local/share/web-vault`.
- Required variable `DATABASE_URL`: default is an embedded database file `/srv/data/vaultwarden.db` on the volume (keep the default unless needed). It also accepts `postgresql://` (store as secret, same private network as a `postgresql` service).
- Env reference: https://github.com/dani-garcia/vaultwarden/blob/main/.env.template

## Setup flow
1. Create the service, attach the volume at `data`, and set `DOMAIN` (public URL, such as `https://vw.example.com`) so email links and clients use the right host. Optionally set `ADMIN_TOKEN` (secret, prefer an Argon2 PHC string; if unset the admin panel is disabled). Deploy. For a service named `vw`:
```json
["volume", "create", "vw-data", "--service", "vw", "--mount", "data", "--size", "<MB>"]
["env", "set", "vw", "DOMAIN=https://vw.example.com", "ADMIN_TOKEN=<argon2 string>", "--secret", "ADMIN_TOKEN"]
```
2. The user opens the public URL and registers the first account in the web vault. Then consider `env set vw SIGNUPS_ALLOWED=false` to stop open registration.

## Useful variables
| Variable | Meaning |
| --- | --- |
| `DOMAIN` | public URL |
| `SIGNUPS_ALLOWED` | `true` by default; `false` stops registration |
| `SIGNUPS_VERIFY` | `false` default; `true` needs SMTP |
| `SIGNUPS_DOMAINS_WHITELIST` | domains allowed to register when signups are off |
| `INVITATIONS_ALLOWED` | `true` default; org admins can invite when signups are off |
| `ADMIN_TOKEN` | admin interface token (secret) |
| `SMTP_HOST` or `USE_SENDMAIL`, `SMTP_FROM` | enable mail (also set `DOMAIN`) |
| `SMTP_USERNAME`, `SMTP_PASSWORD` (secret) | credentials; password required if a username is set |
| `SMTP_SECURITY` | `starttls` (587, default), `force_tls` (465), `off` (25) |
| `SMTP_PORT` | override the port |
| `LOG_LEVEL` | `trace`, `debug`, `info` (default), `warn`, `error`, `off` |
| `IP_HEADER_TRUSTED_PROXIES` | defaults to `local`; `all` or IP and CIDR list |

Settings changed in the admin interface override the environment and are saved in `/srv/data/config.json`. `env set` and `env unset` change only the named variables.

## Connecting
Clients (Bitwarden apps and browser extensions) use the public URL as the server address. Services on the same private network can use `<service>.<network>.internal:8080`.

## Day 2
- Backups: snapshot the volume (`snapshot create <volume> <name>`; database file and vault attachments). With PostgreSQL also back up that service.
- Never print `ADMIN_TOKEN` or database URLs. Logs: `service logs <service>`.
