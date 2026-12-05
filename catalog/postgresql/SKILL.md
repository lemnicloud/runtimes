---
name: use-runtime-postgresql
description: PostgreSQL.
---

# PostgreSQL runtime (application)

## What it is
- Ready-made application, PostgreSQL 18.7, entrypoint `/usr/local/bin/angelcloud-postgres`. Runs as UID 1000 (user `postgresql`), not as a separate `postgres` OS user.
- **Private only**: no public URL, no Traffic tab, not on-demand eligible. Create it on a private network so other services on that network reach it. Default and only port: 5432 (`PORT` overrides TCP port and socket suffix).
- **Volume required**: attach one at mount path `data` (`/srv/data`). Without it the entrypoint exits with an error. `PGDATA` defaults to `/srv/data/pgdata`. A service with a volume runs one cell and restarts briefly on each deploy.
- No required environment variables. Old `POSTGRES_PASSWORD` / `POSTGRES_USER` style initialization does not exist; use the actions below.
- Shell (service Shell tab) exports `PGHOST=/tmp/postgres`, `PGUSER=postgres`, `PGDATABASE=postgres`, `PGPORT=$PORT`, history off, no password. `psql` connects as `postgres` over a private unix socket (peer authentication for the service account only) without needing the password.

## First-run sequence (setup order)
1. Create the service on a private network (`network list`, or `network create <name>`), attach the volume, and deploy with `service deploy pg`. Example names:
```json
["service", "create", "pg", "--runtime", "postgresql", "--tier", "<smallest tier>", "--network", "backend"]
["volume", "create", "pg-data", "--service", "pg", "--mount", "data", "--size", "<MB>"]
```
2. `action list pg` shows the setup order: `admin.password`. On a fresh volume the cell waits with no listener and no database, and deployment readiness needs the port open, so the deploy may not finish until this step runs.
3. Run `action run pg admin.password`. The password (8 to 1024 characters) is generated and printed once; pass `--password` to choose one. This first run does `initdb -U postgres`, then starts PostgreSQL. If skipped, the service waits forever.
4. Tell the user the password once (the `postgres` administrator role; the username cannot be changed).

The same action later rotates the `postgres` password in place (no restart, no old password needed). If it finishes `unknown`, inspect before retrying.

## Actions
| Key | Where | Field flags | Notes |
| --- | --- | --- | --- |
| `admin.password` | setup | `--password` | init on a fresh volume, rotation afterwards |
| `user.create` | table `users` | `--username` (max 63), `--password`, `--create-database` (default true) | creates a login role with no superuser, createdb, createrole, replication rights; with `--create-database` also creates a database with the same name owned by the user |
| `password.change` | `users` row | `--password` | not available for `postgres` or `pg_*` roles (use `admin.password` for the administrator) |
| `user.delete` | `users` row, **destructive** | none | cannot delete roles that own databases or objects, `postgres`, or `pg_*` roles |
| `database.create` | table `databases` | `--database` (max 63), `--owner` (existing user, default `postgres`) | creates only the database; duplicates are rejected, names with NUL or line breaks are rejected, prefix `angelcloud_drop_` is reserved |
| `database.delete` | `databases` row, **destructive** | `--confirm true` (required) | permanently deletes all data and keeps the owner role; `postgres`, `template0`, `template1`, template databases are protected; open connections or prepared transactions block it (it never terminates sessions) |

Tables: `users` (columns `username`, `superuser`; lists only login roles), `databases` (columns `database`, `owner`). Read them with `action table pg users` (default 50 rows, `--limit` up to 100, `--cursor` for the next page). Each row has an `id` and per-action availability with a reason.

Typical app provisioning: `user.create` (gives the app its own role and a database of the same name instead of using `postgres`), then hand the app a connection string.

Deleting a user who owns a database: delete the database first (or reassign ownership in Shell), then `user.delete`. If `database.delete` ends `execution_unknown`, look in `pg_database` for a name starting with `angelcloud_drop_` before retrying, and never delete a replacement database.

## Running table actions
- Table actions take `--table`; row actions also take `--row` with the row ID. The row supplies `username` or `database`, so never pass those for a row action.
```json
["action", "run", "pg", "user.create", "--table", "users", "--username", "app"]
["action", "run", "pg", "password.change", "--table", "users", "--row", "<row id>"]
["action", "run", "pg", "database.delete", "--table", "databases", "--row", "<row id>", "--confirm", "true", "--yes"]
```
- A password left out is generated and printed once. Show it to the user exactly once and never repeat it; no action returns a stored password. A chosen `--password` is 8 to 1024 characters with no NUL or line breaks.
- Destructive actions need an explicit yes from the user first, then `--yes`.
- `action run` follows the run. If it returns before the run finishes, run the `next` command it prints.

## Connecting from other services
Put the client service on the same private network (`service update <client> --network <network>`). Hostname is `<service>.<network>.internal`, port 5432; `network services <network>` lists each endpoint:
```text
postgres://<user>:<password>@<service>.<network>.internal:5432/<database>
```
Store the full URL as a secret variable on the client service: `env set <client> DATABASE_URL=<url> --secret DATABASE_URL`. TCP uses SCRAM-SHA-256. Other ready-made apps that accept a `postgresql://` URL (Pocket ID `DB_CONNECTION_STRING`, Vaultwarden `DATABASE_URL`) can use it too. Never put the URL in non-secret variables or source code.

## Operations and troubleshooting
- Backups: snapshot the volume (`snapshot create <volume> <name>`; point-in-time, crash-consistent, not a logical dump). `snapshot restore <volume> <snapshot> --name <new volume>` restores into a new volume. For a logical dump, use `pg_dump` from the Shell.
- Existing clusters keep their roles and databases; startup only manages a local peer rule block in `pg_hba.conf` and `pg_ident.conf` and preserves your own rules. A legacy cluster with no `postgres` role needs that role created manually before `admin.password` can manage it.
- Logs go to stderr (`service logs <service>`). Shared memory uses sysv.
- Actions may become available while the cell is still starting, but deployment readiness needs the port accepting connections.
