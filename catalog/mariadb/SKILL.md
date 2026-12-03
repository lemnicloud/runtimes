---
name: use_runtime_mariadb
description: Runtime guide for MariaDB 11.8 services: private network and data volume prerequisites, first-run root password operation, user and database management operations, connection strings, and day-2 tasks. Load when creating, setting up, connecting to, or operating a MariaDB or MySQL compatible service.
---

# MariaDB runtime (application)

## What it is
- Ready-made application, MariaDB 11.8.10 (MySQL compatible), entrypoint `/usr/local/bin/angelcloud-mariadb`, packages `mariadb118-server` and `openssl`. Runs as UID 1000 (user `mariadb`).
- **Private only**: no public URL, no Traffic tab, not on-demand eligible. Create it with a `network`. Default and only port: 3306 (`PORT` overrides). Listens on `0.0.0.0` with `--skip-name-resolve`.
- **Volume required**: attach one at mount path `data` (`/srv/data`). `MARIADB_DATADIR` defaults to `/srv/data/mysql` and must stay under `/srv/data` with no `..`. One cell only.
- No required environment variables. The old `MARIADB_ROOT_PASSWORD` variable is ignored; use the operations below.
- Shell exports `MYSQL_UNIX_PORT=/tmp/mariadb/mariadb.sock`, `MYSQL_TCP_PORT=$PORT`, history off. Client defaults use user `root` over the socket, so the `mariadb` client works in Shell without a password. TCP always needs the root password.

## First-run sequence (post_install)
1. Create the service (runtime `mariadb`, volume at `data`, private network), then deploy.
2. `operations list <service>`: `post_install_operations` is `["admin.password"]`.
3. Invoke **`admin.password`** ("Set admin password"), field `password` (8 to 1024 chars). On a fresh volume the server waits with TCP closed. The first call creates the system tables in a staging directory, sets the `root` password, then starts the normal server. Skipping it leaves the service waiting.
4. Poll to `succeeded`; give the user the password once. The account is always `root` (no custom username).

Later calls rotate the password with no restart. Every `root` host account gets the same password, and `root@%` is created when needed for private network clients.

## Operations (descriptor keys)
| Key | Kind | Fields | Notes |
| --- | --- | --- | --- |
| `admin.password` | visible, post_install | `password` | root setup and rotation |
| `user.create` | hidden, table `users` header action | `username` (max 128), `password`, `create_database` (default true) | account host is always `%`; no global privileges; with `create_database` creates a same-named database and grants access only to that database |
| `password.change` | hidden, `users` row action | `username` (bound), `password` | |
| `user.delete` | hidden, `users` row action, **destructive** | `username` (bound) | removes the account and grants; databases and data are kept; active sessions block it |
| `database.create` | hidden, table `databases` header action | `database` (max 64), `username` (optional existing account to grant access) | names cannot contain dots, slashes, backslashes, or trailing spaces; system names and the reserved `ac_rpc` marker names are rejected |
| `database.delete` | hidden, `databases` row action, **destructive** | `database` (bound), `confirm` (must be sent true) | permanently deletes all data; accounts are kept; active sessions block it |

Tables: `users` (column `username`; wildcard-host accounts only), `databases` (column `database`). Bound fields: `username` for users rows, `database` for databases rows.

Row identity: accounts and databases created through these operations carry hidden markers (a privilege-free `ac_rpc_<random>` role and an `ac_rpc=<random>` schema comment). Keep them intact. Objects without a marker are visible but read-only here; manage those from Shell. If a later step of creation fails the result is `execution_unknown`, with a locked account possibly left behind: inspect before retrying and never overwrite existing accounts.

Privilege note: MariaDB keeps database privilege entries after a database is deleted, so recreating the same name can restore access for users who previously had it.

## How the operations are invoked
Follow the `service-operations` skill for the mechanics (`operations list`, `inspect`, `read-table`, `invoke`, `operation-runs get`). Runtime-specific facts:
- Operations marked hidden are never invoked standalone. Run them as table actions: header action context is `{"table":"<table>","action":"<operation>"}`; row action context also needs `row_key` (the row `id`) and `row_revision` (the row `revision`) from `operations read-table`. Never send bound fields (see below) in `values`.
- A fresh `request_key` for each new attempt; reuse the key only to retry the same one.
- Passwords: use the generator-compatible alphabet `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_=+[]{}:,.?` (8 to 1024 characters, no NUL or line breaks, 20 characters recommended). Generate it yourself, show it to the user exactly once, send it in `values`, and never read it back or repeat it later. The form field clears afterwards and no operation returns a stored password.
- Destructive operations need an explicit yes from the user first.

## Connecting from other services
Same private network, hostname `<service>.<network>.internal`, port 3306:
```text
mysql://<user>:<password>@<service>.<network>.internal:3306/<database>
```
Store credentials as secret environment variables on the client service. Give each app its own user and matching database (`user.create` with `create_database: true`) rather than `root`. The `wordpress` runtime connects to MariaDB through its own setup operation using such a user.

## Day 2
- Backups: volume snapshots are crash-consistent, not logical dumps. Restore attaches a snapshot as a new volume. For a logical dump run `mariadb-dump` in Shell.
- Custom authentication plugins on an existing local `root` account need manual migration to native password plus socket.
- Logs go to stderr (`services logs`).
