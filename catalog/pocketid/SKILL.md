---
name: use-runtime-pocketid
description: Pocket ID, passkey OIDC provider.
---

# Pocket ID

An OpenID Connect provider where people sign in with passkeys, for single sign-on to other apps. It runs as a public web service with its data on a volume.

## Before you start

- **Defaults:** a name from the user's request (here `id`), the smallest tier from `runtime show pocketid`, a 1024 MB volume, and the embedded database.
- Generate an encryption key from a real random source, at least 16 bytes, for example `openssl rand -base64 32`. It is required, stored as a secret, and can't change after create. Never print it.
- The embedded database lives on the volume. For PostgreSQL, when the user wants it, create a user and database with the use-runtime-postgresql skill and build `postgresql://<user>:<password>@<endpoint>/<database>`, with the endpoint from `network services <network>` and the user and password percent-encoded.

## Create and set up

1. Create the service with the key and attach a volume. For PostgreSQL, add `--network <network>`, `--env DB_CONNECTION_STRING=<url>`, and `--secret DB_CONNECTION_STRING`.
```json
["--namespace", "<slug>", "service", "create", "id", "--runtime", "pocketid", "--tier", "<tier>", "--env", "ENCRYPTION_KEY=<generated key>"]
["--namespace", "<slug>", "volume", "create", "id-data", "--service", "id", "--size", "<MB>"]
```
2. Set `APP_URL` before the first deploy; passkeys are bound to it. Use `url` from `service show id`, or `https://<hostname>` after `domain add id <hostname>`. This doesn't deploy a never-deployed service.
```json
["--namespace", "<slug>", "env", "set", "id", "APP_URL=<url>"]
```
3. Deploy. If it returns early, run the `next` command it prints.
```json
["--namespace", "<slug>", "service", "deploy", "id"]
```
4. `setup.open` is instructions only; nothing to run or mark done. Give the user `<APP_URL>/setup` to create the first administrator with a passkey right away.

## Everyday tasks

- **Users, groups, OIDC clients:** managed in Pocket ID's admin pages.
- **Variables:** `env set` changes only the named variables; a running service redeploys. Apps on the private network can use `INTERNAL_APP_URL=http://id.<network>.internal:1411`.
- **Settings as variables (only with `UI_CONFIG_DISABLED=true`):** `ALLOW_USER_SIGNUPS` (`disabled`, `withToken`, `open`), `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD` (secret), `SMTP_TLS` (`none`, `starttls`, `tls`), `EMAIL_VERIFICATION_ENABLED`. Otherwise set them in the app. Booleans are exactly `true` or `false`; an empty value counts as set, so use `env unset`.
- **New encryption key:** not possible; create a new service.

## Backups

Snapshot the volume, and the PostgreSQL volume if used. To restore, confirm with the user, restore into a new volume, detach the old one, and attach the new one; the service restarts by itself.
```json
["--namespace", "<slug>", "snapshot", "create", "id-data", "<snapshot name>"]
["--namespace", "<slug>", "snapshot", "restore", "id-data", "<snapshot name>", "--name", "id-data-restored"]
["--namespace", "<slug>", "volume", "update", "id-data", "--service", ""]
["--namespace", "<slug>", "volume", "update", "id-data-restored", "--service", "id", "--mount", "data"]
```

## Troubleshooting

- **`service create` asks for `ENCRYPTION_KEY`:** pass a generated key with `--env`.
- **Passkeys fail:** `APP_URL` must equal the browser's address. Passkeys made under an old address stop working.
- **PostgreSQL won't connect:** join its network and percent-encode the user and password.
- **Mail or signup variables ignored:** set `UI_CONFIG_DISABLED=true`.
