---
name: use-runtime-vaultwarden
description: Vaultwarden, Bitwarden compatible.
---

# Vaultwarden

A Bitwarden-compatible password manager server with the web vault. It runs as a public web service with its data on a volume. It has no actions; setup happens in the app.

## Before you start

- **Defaults:** a name from the user's request (here `vw`), the smallest tier from `runtime show vaultwarden`, a 1024 MB volume, and SQLite.
- SQLite is `DATABASE_URL=sqlite:///srv/data/vaultwarden.db`, filled in at create. For PostgreSQL, when the user wants it, create a user and database with the use-runtime-postgresql skill; the URL is `postgresql://<user>:<password>@<endpoint>/<database>`, endpoint from `network services <network>`, user and password percent-encoded.

## Create and set up

1. Create the service and attach a volume. For PostgreSQL, add `--network <network>`, `--env DATABASE_URL=<url>`, and `--secret DATABASE_URL`.
```json
["--namespace", "<slug>", "service", "create", "vw", "--runtime", "vaultwarden", "--tier", "<tier>"]
["--namespace", "<slug>", "volume", "create", "vw-data", "--service", "vw", "--size", "<MB>"]
```
2. Set `DOMAIN` to `url` from `service show vw`, or `https://<hostname>` after `domain add vw <hostname>`. This doesn't deploy a never-deployed service.
```json
["--namespace", "<slug>", "env", "set", "vw", "DOMAIN=<url>"]
```
3. Deploy. If it returns early, run the `next` command it prints.
```json
["--namespace", "<slug>", "service", "deploy", "vw"]
```
4. Give the user the address to create their account; Bitwarden apps use it as a self-hosted server. Then offer `SIGNUPS_ALLOWED=false` to stop open registration.

## Everyday tasks

- **Admin page:** `<url>/admin`, off until `ADMIN_TOKEN` is set. The user runs `vaultwarden hash` in the console's Shell tab, copies the `$argon2id$...` value without quotes, and signs in with the password they typed. A long random token also works. In a terminal, single-quote it. Never print it.
```json
["--namespace", "<slug>", "env", "set", "vw", "ADMIN_TOKEN=<argon2 hash>", "--secret", "ADMIN_TOKEN"]
```
- **Variables:** `env set` changes only the named variables; a running service redeploys. Admin page settings override them. Common: `SIGNUPS_ALLOWED`, `INVITATIONS_ALLOWED`, `SMTP_HOST`, `SMTP_FROM`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD` (secret), `LOG_LEVEL`.
- **Lost master password:** can't be recovered.

## Backups

Snapshot the volume (and PostgreSQL's, if used). To restore, confirm with the user, restore into a new volume, detach the old one, and attach the new one; the service restarts by itself.
```json
["--namespace", "<slug>", "snapshot", "create", "vw-data", "<snapshot name>"]
["--namespace", "<slug>", "snapshot", "restore", "vw-data", "<snapshot name>", "--name", "vw-data-restored"]
["--namespace", "<slug>", "volume", "update", "vw-data", "--service", ""]
["--namespace", "<slug>", "volume", "update", "vw-data-restored", "--service", "vw", "--mount", "data"]
```

## Troubleshooting

- **`action list` fails:** expected; there are no actions.
- **Admin password rejected:** an unquoted `$` in a terminal cut the hash off; set it again.
- **Wrong address in emails or clients:** fix `DOMAIN`.
- **Variable change ignored:** change it in the admin page.
- **PostgreSQL won't connect:** join its network and percent-encode the user and password.
