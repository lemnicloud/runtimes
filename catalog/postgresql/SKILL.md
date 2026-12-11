---
name: use-runtime-postgresql
description: PostgreSQL.
---

# PostgreSQL

A private PostgreSQL database. It has no public URL; only services on the same private network reach it.

## Create and set up

**Defaults:** the smallest tier, a 1024 MB volume, and, for a database serving an app, names after the app, such as service `blog-db` on the app's network or a new network named `blog`. Examples use network `backend`, service `pg`, volume `pg-data`.

1. Reuse a network from `network list`, or create one.
```json
["--namespace", "<slug>", "network", "create", "backend"]
```
2. Create the service. `runtime show postgresql` lists tiers, smallest first.
```json
["--namespace", "<slug>", "service", "create", "pg", "--runtime", "postgresql", "--tier", "<tier>", "--network", "backend"]
```
3. Attach the required data volume. The service then runs one cell.
```json
["--namespace", "<slug>", "volume", "create", "pg-data", "--service", "pg", "--size", "<MB>"]
```
4. Start the deploy without waiting.
```json
["--namespace", "<slug>", "service", "deploy", "pg", "--detach"]
```
5. Run `action list pg` until `admin.password` is available, then run it to set the password of the administrator `postgres`. Leave out `--password` to generate one, or pass 8 to 1024 characters.
```json
["--namespace", "<slug>", "action", "run", "pg", "admin.password"]
```
6. Wait for the deploy.
```json
["--namespace", "<slug>", "deployment", "show", "pg", "--wait"]
```

Never wait on the deploy before step 5: a new database accepts no connections until `admin.password` has run. Show a generated password (20 characters) to the user once; it can't be shown again. Run `admin.password` again to replace a lost one. Variables such as `POSTGRES_PASSWORD` have no effect.

## Connect an app

1. Give each app its own user and a same-named database it owns, not `postgres`:
```json
["--namespace", "<slug>", "action", "run", "pg", "user.create", "--table", "users", "--username", "app"]
```
2. Put the app on the network if needed: `service update app --network backend`.
3. Read the endpoint (host:port) from `network services backend`. Don't assume port 5432.
4. Build `postgresql://<user>:<password>@<endpoint>/<database>`. Percent-encode the user and password, which generated passwords need: everything except letters, digits, `-`, `.`, `_`, `~` (`@` `%40`, `:` `%3A`, `#` `%23`, `/` `%2F`, `?` `%3F`, `%` `%25`). Separate host, user and password settings need no encoding.
5. Store it as a secret under the name the app expects (Pocket ID: `DB_CONNECTION_STRING`). A running app redeploys.
```json
["--namespace", "<slug>", "env", "set", "app", "DATABASE_URL=<url>", "--secret", "DATABASE_URL"]
```

## Manage users and databases

List rows with `action table pg users` and `action table pg databases` (`--limit` up to 100, `--cursor` for more); `action show pg <action>` lists fields. Row actions take `--table <table> --row <id>` and fill the name from the row; don't pass it.

- `user.create` (table `users`): `--username`, `--password`, `--create-database` (default on: a same-named database the user owns; fails if it exists). No administrator rights. Up to 63 bytes; `postgres` and `pg_…` are rejected.
- `password.change` (`users` row): `--password`. For `postgres`, use `admin.password`.
- `user.delete` (`users` row, destructive): refused while the user has active connections, owns databases or objects, or has dependent grants. Delete its databases first; the user reassigns the rest in the Shell tab.
- `database.create` (table `databases`): `--database` (up to 63 bytes), `--owner` (an existing user, default `postgres`; pass the app's user).
- `database.delete` (`databases` row, destructive): needs `--confirm`. Deletes all data; the owner stays. System and template databases are protected.

A left-out password is generated and printed once. Destructive actions need the user's yes, then `--yes`.
```json
["--namespace", "<slug>", "action", "run", "pg", "database.delete", "--table", "databases", "--row", "<row id>", "--confirm", "--yes"]
```

Run SQL with `service exec`: `psql -U postgres` connects without a password. Read freely; get the user's yes before changing data, grants or ownership. An import up to 1 MB goes in with `--stdin`; a larger one, in the console's Shell tab.
```json
["--namespace", "<slug>", "service", "exec", "pg", "--", "psql -U postgres -c '\\l'"]
```

## Backups

Snapshots are crash-consistent volume copies; take one before deleting data. Restoring creates a new volume.
```json
["--namespace", "<slug>", "snapshot", "create", "pg-data", "<name>"]
["--namespace", "<slug>", "snapshot", "restore", "pg-data", "<snapshot>", "--name", "<new volume>"]
```
For a logical dump, `service exec pg -- "pg_dump -U postgres <database>"` prints it, up to 1 MB; a larger one, the user runs in the Shell tab.

## Troubleshooting

- First deploy never finishes: run `admin.password`, then `deployment show pg --wait`.
- App can't reach the host: same network, endpoint from `network services`.
- Password authentication failed: wrong or unencoded password. Reset it with `password.change` and update the secret.
- Unsupported authentication method: the driver is too old for SCRAM-SHA-256. Upgrade it.
- Delete blocked by active connections: actions never close them. Stop the apps using it, or, with the user's yes, end the sessions with `service exec` (`psql -U postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '<db>'"`).
- `user.create` fails without detail: the name exists or is invalid.
- "This user changed" or "This database changed": read the table again for the new row ID.
- `user.create` ends `execution_unknown`: the database may exist with a hidden user that can't log in. Check `action table pg databases`, inspect with `service exec`, and fix it only with the user's yes before any retry.
- `database.delete` ends `execution_unknown`: an unfinished deletion shows as a protected row in the databases table, data intact. Inspect it with `service exec` before any retry.
- Other errors: `service logs pg`.
