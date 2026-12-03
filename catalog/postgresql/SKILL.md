---
name: use-runtime-postgresql
description: Runtime guide for PostgreSQL 18 services: private network and data volume prerequisites, first-run admin password operation, user and database management operations, connection strings, and day-2 tasks. Load when creating, setting up, connecting to, or operating a PostgreSQL service.
---

# PostgreSQL runtime (application)

## What it is
- Ready-made application (`application: true`), PostgreSQL 18.7, entrypoint `/usr/local/bin/angelcloud-postgres`. Runs as UID 1000 (user `postgresql`), not as a separate `postgres` OS user.
- **Private only**: no public URL, no Traffic tab, not on-demand eligible. Create it with a `network` so other services on that private network reach it. Default and only port: 5432 (`PORT` overrides TCP port and socket suffix).
- **Volume required**: attach one at mount path `data` (`/srv/data`). Without it the entrypoint exits with an error. `PGDATA` defaults to `/srv/data/pgdata`. A service with a volume runs one cell and restarts briefly on each deploy.
- No required environment variables. Old `POSTGRES_PASSWORD` / `POSTGRES_USER` style initialization does not exist; use the operations below.
- Shell (service Shell tab) exports `PGHOST=/tmp/postgres`, `PGUSER=postgres`, `PGDATABASE=postgres`, `PGPORT=$PORT`, history off, no password. `psql` connects as `postgres` over a private unix socket (peer authentication for the service account only) without needing the password.

## First-run sequence (post_install)
1. Create the service (runtime `postgresql`, a volume at `data`, a private network). Deploy (`service-deploy`).
2. `operations list <service>`: `post_install_operations` is `["admin.password"]`.
3. Invoke **`admin.password`** ("Set admin password"), one field `password` (`password_random`, 8 to 1024 chars). On a fresh volume the cell waits with no listener and no database. This first call runs `initdb -U postgres`, then starts PostgreSQL. If skipped, the service waits forever.
4. Poll the run until `succeeded`. Tell the user the password once (the `postgres` administrator role, username cannot be changed).

The same operation later rotates the `postgres` password in place (no restart, no old password needed). If it finishes `unknown`, inspect before retrying.

## Operations (descriptor keys)
| Key | Kind | Fields | Notes |
| --- | --- | --- | --- |
| `admin.password` | visible, post_install | `password` | init on a fresh volume, rotation afterwards |
| `user.create` | hidden, table `users` header action | `username` (max 63), `password`, `create_database` (boolean, default true) | creates a login role with no superuser, createdb, createrole, replication rights; with `create_database` also creates a database with the same name owned by the user |
| `password.change` | hidden, `users` row action | `username` (bound), `password` | not available for `postgres` or `pg_*` roles (use `admin.password` for the administrator) |
| `user.delete` | hidden, `users` row action, **destructive** | `username` (bound) | cannot delete roles that own databases or objects, `postgres`, or `pg_*` roles |
| `database.create` | hidden, table `databases` header action | `database` (max 63), `owner` (existing user, default `postgres`) | creates only the database; duplicates are rejected, names with NUL or line breaks are rejected, prefix `angelcloud_drop_` is reserved |
| `database.delete` | hidden, `databases` row action, **destructive** | `database` (bound), `confirm` (boolean, must be sent true) | permanently deletes all data and keeps the owner role; `postgres`, `template0`, `template1`, template databases are protected; open connections or prepared transactions block it (it never terminates sessions) |

Tables (read with `operations read-table`, keyset pagination, default 50, max 100 rows): `users` (columns `username`, `superuser`; lists only login roles), `databases` (columns `database`, `owner`). Each row has `id`, `revision`, and per-action `available` and `reason`.

Bound fields: `users` rows bind `username`; `databases` rows bind `database`.

Typical app provisioning: `user.create` with `create_database: true` (gives the app its own role and database instead of using `postgres`), then hand the app a connection string.

Deleting a user who owns a database: delete the database first (or reassign ownership in Shell), then `user.delete`. If `database.delete` ends `execution_unknown`, look in `pg_database` for a name starting with `angelcloud_drop_` before retrying, and never delete a replacement database.

## How the operations are invoked
Follow the `service-operations` skill for the mechanics (`operations list`, `inspect`, `read-table`, `invoke`, `operation-runs get`). Runtime-specific facts:
- Operations marked hidden are never invoked standalone. Run them as table actions: header action context is `{"table":"<table>","action":"<operation>"}`; row action context also needs `row_key` (the row `id`) and `row_revision` (the row `revision`) from `operations read-table`. Never send bound fields (see below) in `values`.
- A fresh `request_key` for each new attempt; reuse the key only to retry the same one.
- Passwords: use the generator-compatible alphabet `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_=+[]{}:,.?` (8 to 1024 characters, no NUL or line breaks, 20 characters recommended). Generate it yourself, show it to the user exactly once, send it in `values`, and never read it back or repeat it later. The form field clears afterwards and no operation returns a stored password.
- Destructive operations need an explicit yes from the user first.

## Connecting from other services
Put the client service on the same private network. Hostname is `<service>.<network>.internal`, port 5432:
```text
postgres://<user>:<password>@<service>.<network>.internal:5432/<database>
```
Store the full URL as a secret environment variable on the client service (for example `DATABASE_URL`). TCP uses SCRAM-SHA-256. Other ready-made apps that accept a `postgresql://` URL (Pocket ID `DB_CONNECTION_STRING`, Vaultwarden `DATABASE_URL`) can use it too. Never put the URL in non-secret variables or source code.

## Operations and troubleshooting
- Backups: snapshot the volume (point-in-time, crash-consistent, not a logical dump). Restore means attaching a snapshot as a new volume. For a logical dump, use `pg_dump` from the Shell.
- Existing clusters keep their roles and databases; startup only manages a local peer rule block in `pg_hba.conf` and `pg_ident.conf` and preserves your own rules. A legacy cluster with no `postgres` role needs that role created manually before `admin.password` can manage it.
- Logs go to stderr (`services logs`). Shared memory uses sysv.
- Operations may attach while the cell is still starting, but deployment readiness needs the port accepting connections.
