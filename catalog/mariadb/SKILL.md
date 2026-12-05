---
name: use-runtime-mariadb
description: MariaDB, MySQL compatible.
---

# MariaDB runtime (application)

## What it is
- Ready-made application, MariaDB 11.8.10 (MySQL compatible), entrypoint `/usr/local/bin/angelcloud-mariadb`, packages `mariadb118-server` and `openssl`. Runs as UID 1000 (user `mariadb`).
- **Private only**: no public URL, no Traffic tab, not on-demand eligible. Create it on a private network. Default and only port: 3306 (`PORT` overrides). Listens on `0.0.0.0` with `--skip-name-resolve`.
- **Volume required**: attach one at mount path `data` (`/srv/data`). `MARIADB_DATADIR` defaults to `/srv/data/mysql` and must stay under `/srv/data` with no `..`. One cell only.
- No required environment variables. The old `MARIADB_ROOT_PASSWORD` variable is ignored; use the actions below.
- Shell exports `MYSQL_UNIX_PORT=/tmp/mariadb/mariadb.sock`, `MYSQL_TCP_PORT=$PORT`, history off. Client defaults use user `root` over the socket, so the `mariadb` client works in Shell without a password. TCP always needs the root password.

## First-run sequence (setup order)
1. Create the service on a private network (`network list`, or `network create <name>`), attach the volume, and deploy with `service deploy db`. Example names:
```json
["service", "create", "db", "--runtime", "mariadb", "--tier", "<smallest tier>", "--network", "backend"]
["volume", "create", "db-data", "--service", "db", "--mount", "data", "--size", "<MB>"]
```
2. `action list db` shows the setup order: `admin.password`. On a fresh volume the server waits with TCP closed until this step runs.
3. Run `action run db admin.password`. The password (8 to 1024 characters) is generated and printed once; pass `--password` to choose one. The first run creates the system tables in a staging directory, sets the `root` password, then starts the normal server. Skipping it leaves the service waiting.
4. Give the user the password once. The account is always `root` (no custom username).

Later runs rotate the password with no restart. Every `root` host account gets the same password, and `root@%` is created when needed for private network clients.

## Actions
| Key | Where | Field flags | Notes |
| --- | --- | --- | --- |
| `admin.password` | setup | `--password` | root setup and rotation |
| `user.create` | table `users` | `--username` (max 128), `--password`, `--create-database` (default true) | account host is always `%`; no global privileges; with `--create-database` creates a same-named database and grants access only to that database |
| `password.change` | `users` row | `--password` | |
| `user.delete` | `users` row, **destructive** | none | removes the account and grants; databases and data are kept; active sessions block it |
| `database.create` | table `databases` | `--database` (max 64), `--username` (optional existing account to grant access) | names cannot contain dots, slashes, backslashes, or trailing spaces; system names and the reserved `ac_rpc` marker names are rejected |
| `database.delete` | `databases` row, **destructive** | `--confirm true` (required) | permanently deletes all data; accounts are kept; active sessions block it |

Tables: `users` (column `username`; wildcard-host accounts only), `databases` (column `database`). List rows and their IDs with `action table db users` or `action table db databases`.

Row identity: accounts and databases created through these actions carry hidden markers (a privilege-free `ac_rpc_<random>` role and an `ac_rpc=<random>` schema comment). Keep them intact. Objects without a marker are visible but read-only here; manage those from Shell. If a later step of creation fails the result is `execution_unknown`, with a locked account possibly left behind: inspect before retrying and never overwrite existing accounts.

Privilege note: MariaDB keeps database privilege entries after a database is deleted, so recreating the same name can restore access for users who previously had it.

## Running table actions
- Table actions take `--table`; row actions also take `--row` with the row ID. The row supplies `username` or `database`, so never pass those for a row action.
```json
["action", "run", "db", "user.create", "--table", "users", "--username", "app"]
["action", "run", "db", "password.change", "--table", "users", "--row", "<row id>"]
["action", "run", "db", "database.delete", "--table", "databases", "--row", "<row id>", "--confirm", "true", "--yes"]
```
- A password left out is generated and printed once. Show it to the user exactly once and never repeat it; no action returns a stored password. A chosen `--password` is 8 to 1024 characters with no NUL or line breaks.
- Destructive actions need an explicit yes from the user first, then `--yes`.
- `action run` follows the run. If it returns before the run finishes, run the `next` command it prints.

## Connecting from other services
Same private network, hostname `<service>.<network>.internal`, port 3306. `network services <network>` lists each service's private endpoint.
```text
mysql://<user>:<password>@<service>.<network>.internal:3306/<database>
```
Store credentials as secret variables on the client service (`env set <client> DATABASE_URL=<url> --secret DATABASE_URL`). Give each app its own user and matching database (`user.create`, which creates the database by default) rather than `root`. The `wordpress` runtime connects to MariaDB through its own setup action using such a user.

## Day 2
- Backups: volume snapshots (`snapshot create <volume> <name>`) are crash-consistent, not logical dumps. `snapshot restore <volume> <snapshot> --name <new volume>` restores into a new volume. For a logical dump run `mariadb-dump` in Shell.
- Custom authentication plugins on an existing local `root` account need manual migration to native password plus socket.
- Logs go to stderr (`service logs <service>`).
