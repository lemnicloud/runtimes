---
name: use-runtime-mariadb
description: MariaDB, MySQL compatible.
---

# MariaDB

A private MySQL-compatible database. It has no public URL; only services on the same private network reach it.

## Create and set up

**Defaults:** the smallest tier, a 1024 MB volume, and, for a database serving an app, names after the app, such as service `blog-db` on the app's network or a new network named `blog`. Examples use network `backend`, service `db`, volume `db-data`.

1. Reuse a network from `network list`, or create one.
```json
["--namespace", "<slug>", "network", "create", "backend"]
```
2. Create the service. `runtime show mariadb` lists tiers, smallest first.
```json
["--namespace", "<slug>", "service", "create", "db", "--runtime", "mariadb", "--tier", "<tier>", "--network", "backend"]
```
3. Attach the required data volume. The service then runs one cell.
```json
["--namespace", "<slug>", "volume", "create", "db-data", "--service", "db", "--size", "<MB>"]
```
4. Start the deploy without waiting.
```json
["--namespace", "<slug>", "service", "deploy", "db", "--detach"]
```
5. Run `action list db` until `admin.password` is available, then run it to set the password of the administrator `root`. Leave out `--password` to generate one, or pass 8 to 1024 characters.
```json
["--namespace", "<slug>", "action", "run", "db", "admin.password"]
```
6. Wait for the deploy.
```json
["--namespace", "<slug>", "deployment", "show", "db", "--wait"]
```

Never wait on the deploy before step 5: a new database accepts no connections until `admin.password` has run. Show a generated password (20 characters) to the user once; it can't be shown again. Run `admin.password` again to replace a lost one. Variables such as `MARIADB_ROOT_PASSWORD` have no effect.

## Connect an app

1. Give each app its own user and same-named database, not `root`:
```json
["--namespace", "<slug>", "action", "run", "db", "user.create", "--table", "users", "--username", "app"]
```
2. Put the app on the network if needed: `service update app --network backend`.
3. Read the endpoint (host:port) from `network services backend`. Don't assume port 3306.
4. Build `mysql://<user>:<password>@<endpoint>/<database>`. Percent-encode the user and password, which generated passwords need: everything except letters, digits, `-`, `.`, `_`, `~` (`@` `%40`, `:` `%3A`, `#` `%23`, `/` `%2F`, `?` `%3F`, `%` `%25`). Separate host, user and password settings need no encoding.
5. Store it as a secret under the name the app expects. A running app redeploys.
```json
["--namespace", "<slug>", "env", "set", "app", "DATABASE_URL=<url>", "--secret", "DATABASE_URL"]
```

WordPress connects through its own action; see `use-runtime-wordpress`.

## Manage users and databases

List rows with `action table db users` and `action table db databases`; `action show db <action>` lists fields. Row actions take `--table <table> --row <id>` and fill the name from the row; don't pass it.

- `user.create` (table `users`): `--username`, `--password`, `--create-database` (default on: a same-named database the user is granted). No server-wide rights. Up to 128 characters; `root`, `mysql`, `mariadb.sys` and `ac_rpc_…` are rejected. With the matching database, the username must also be a valid database name.
- `password.change` (`users` row): `--password`.
- `user.delete` (`users` row, destructive): removes the account and grants; data stays.
- `database.create` (table `databases`): `--database`, optional `--username` (an account in the `users` table) to grant access. Up to 64 characters, no `.`, `/`, `\` or trailing space, not a system schema.
- `database.delete` (`databases` row, destructive): needs `--confirm`. Deletes all data. Accounts stay, and a new database with the same name gives them their old access back.

A left-out password is generated and printed once. Destructive actions need the user's yes, then `--yes`.
```json
["--namespace", "<slug>", "action", "run", "db", "database.delete", "--table", "databases", "--row", "<row id>", "--confirm", "--yes"]
```

Run SQL with `service exec`: `mariadb` connects as `root` without a password. Read freely; get the user's yes before changing data or grants. An import up to 1 MB goes in with `--stdin`; a larger one, in the console's Shell tab.
```json
["--namespace", "<slug>", "service", "exec", "db", "--", "mariadb -e 'SHOW DATABASES'"]
```

## Backups

Snapshots are crash-consistent volume copies; take one before deleting data. Restoring creates a new volume.
```json
["--namespace", "<slug>", "snapshot", "create", "db-data", "<name>"]
["--namespace", "<slug>", "snapshot", "restore", "db-data", "<snapshot>", "--name", "<new volume>"]
```
For a logical dump, `service exec db -- "mariadb-dump <database>"` prints it, up to 1 MB; a larger one, the user runs in the Shell tab.

## Troubleshooting

- First deploy never finishes: run `admin.password`, then `deployment show db --wait`.
- App can't reach the host: same network, endpoint from `network services`.
- Access denied: wrong or unencoded password. Reset it with `password.change` and update the secret.
- Delete blocked by active connections: actions never close them. Stop the apps using it, or, with the user's yes, end the sessions with `service exec` (`SHOW PROCESSLIST`, then `KILL <id>`).
- "The selected row changed": read the table again for the new row ID.
- `user.create` ends `execution_unknown`: a locked account and its database may exist. Check both tables, inspect with `service exec` (`SELECT user, host FROM mysql.user`), and fix them only with the user's yes before any retry.
- Other errors: `service logs db`.
