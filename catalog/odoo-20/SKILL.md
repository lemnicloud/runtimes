---
name: use-runtime-odoo-20
description: Odoo 20 Community.
---

# Odoo 20

A business app suite with its own web and database manager. It runs as a public web service on PostgreSQL, keeps its data on the `.odoo` volume, and lets Odoo create its own database and administrator.

## Before you start

- **Defaults:** a name from the request (here `odoo`), the smallest tier from `runtime show odoo-20`, a 1024 MB `.odoo` volume, and an existing PostgreSQL service on a private network, or a new one named after the app (network `odoo`, service `odoo-db`) set up with the use-runtime-postgresql skill. For Odoo, choose a PostgreSQL tier with at least 1024 MB of memory; Odoo itself also needs at least 1024 MB, which its runtime minimum enforces. `network services <network> --runtime postgresql` shows existing ones. The examples use `odoo` and `odoo-db`.
- **Ask once, up front,** only for the custom addons repository. Use the repository the user names; it is mounted at `/srv` and loaded as an addons path. If they have none, ask for one; do not invent a URL. For a technical user, add the defaults you will use in the same message.
- **No database name, Odoo administrator email, or Odoo administrator password.** Odoo's database manager collects those in the browser. Do not ask for them.
- **The database manager password is generated.** Leave out `--manager-password` and abcli prints one once. Keep it for the next step and show it to the user.
- **Never use `postgres` as Odoo's database user.** Odoo 20 aborts at startup with `Using the database user 'postgres' is a security risk, aborting.` Create a dedicated role such as `odoo` with `CREATEDB`; the `postgres` administrator is only used to grant that privilege. Use the dedicated role in **Connect database**.
- **The websocket port and route are defaults.** A new service starts with additional port slot 1 on `8072` and `/websocket` routed to it. Do not add them; to omit them, pass `--no-additional-ports` at create.

## Create and set up

1. Create PostgreSQL on a private network if the user has none, following the use-runtime-postgresql skill. Use a tier with at least 1024 MB of memory. Set its administrator password. Odoo 20 refuses to start as the `postgres` database user, so create a dedicated account with `user.create` (`--create-database=false`) and grant `CREATEDB`; Odoo's database manager needs it:
```json
["--namespace", "<slug>", "action", "run", "odoo-db", "user.create", "--table", "users", "--username", "odoo", "--create-database=false"]
["--namespace", "<slug>", "service", "exec", "odoo-db", "--", "psql -U postgres -c 'ALTER ROLE odoo CREATEDB;'"]
```
Use that account's generated password in **Connect database**.
```json
["--namespace", "<slug>", "action", "run", "odoo-db", "admin.password"]
```
2. Create the Odoo service on the same network and attach the `.odoo` volume.
```json
["--namespace", "<slug>", "service", "create", "odoo", "--runtime", "odoo-20", "--tier", "<tier>", "--network", "<network>", "--repo", "<addons repository>", "--start", "angelbase-odoo", "--port", "8069"]
["--namespace", "<slug>", "volume", "create", "odoo-data", "--service", "odoo", "--size", "<MB>"]
```
3. Deploy without waiting. The service waits without a listener until both setup steps are saved; that is expected.
```json
["--namespace", "<slug>", "service", "deploy", "odoo", "--detach"]
```
4. Connect the database with the dedicated account from step 1 (its name and password):
```json
["--namespace", "<slug>", "action", "run", "odoo", "database.configure", "--database", "odoo-db", "--database-user", "odoo", "--database-password", "<saved PostgreSQL password>"]
```
5. Set the database manager password. Leave out the flag to generate it; the run prints it once. Show it to the user and keep it for the next step.
```json
["--namespace", "<slug>", "action", "run", "odoo", "manager.password"]
```
6. Wait until `database.manager.open` is available, then follow the deploy to completion.
```json
["--namespace", "<slug>", "action", "list", "odoo"]
["--namespace", "<slug>", "deployment", "show", "odoo", "--wait"]
```
7. `database.manager.open` is instructions only. Tell the user the address from `service show odoo` plus `/web/database/manager`, the saved manager password, and that they create the database and administrator in Odoo. Do not run the action or ask for the Odoo login. When they finish, Odoo redirects to `/odoo`.

## Everyday tasks

- **Server settings:** the request timeout is in seconds, default `120`; `0` disables it. The CPU and cron limits are fixed at `86400` seconds.
```json
["--namespace", "<slug>", "action", "run", "odoo", "server.configure", "--limit-time-real", "120"]
```
- **New database password or moved database:** run `database.configure` again; other fields keep their current values. Redeploy or restart to apply.
```json
["--namespace", "<slug>", "action", "run", "odoo", "database.configure", "--database-password", "<new password>"]
```
- **Lost database manager password:** run `manager.password` again, show the new one once, and redeploy or restart to apply.
- **Custom addons:** deploy the repository after a push. The addons path is `/srv`, so modules at the repository root load directly.
- **Websocket troubleshooting:** `service show odoo` lists additional ports and `route list odoo` lists routes. If slot 1 or `/websocket` was removed, restore them and deploy; this is for a technical user.
```json
["--namespace", "<slug>", "service", "update", "odoo", "--additional-port-1", "8072:websocket"]
["--namespace", "<slug>", "route", "add", "odoo", "/websocket", "--to", "odoo", "--port-slot", "1"]
["--namespace", "<slug>", "service", "deploy", "odoo"]
```
- **Database isolation:** use a PostgreSQL service dedicated to this Odoo instance. Odoo starts with `list_db = True` and no `db_name` or `dbfilter`, so the manager may see other databases on a shared service.

## Troubleshooting

- **Service stays starting and serves nothing:** the database connection or manager password isn't saved yet. `action list odoo` shows the next step.
- **Database connection fails:** both services must share the network, the PostgreSQL version must be 12 or newer, and the user and password must match. The runtime checks the connection but not database privileges.
- **Database manager refuses to create or restore:** the PostgreSQL account lacks `CREATEDB`. Grant it with `service exec` and `psql -U postgres -c 'ALTER ROLE <user> CREATEDB;'`. Odoo cannot run as the `postgres` user.
- **`/websocket` returns 503 or 502:** the additional port or route is missing, or the deploy hasn't applied it. Check `service show` and `route list`, then redeploy.
- **Manager password lost:** generate a new one with `manager.password` and restart; the old one stops working.
