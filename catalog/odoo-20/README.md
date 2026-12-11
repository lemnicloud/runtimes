# Odoo 20

Odoo 20 Community on FreeBSD 15.1 with an external PostgreSQL service and the
pinned `wkhtmltopdf` 0.12.6 build. This image contains no PostgreSQL server and
never creates a database. Odoo's own database manager creates the database and
first administrator.

## Create a service

1. Create a PostgreSQL service, set its administrator password, and create a
   dedicated PostgreSQL account for Odoo. Odoo 20 refuses to start as the
   `postgres` database user, so this must be a different role with `CREATEDB`;
   Odoo's database manager creates the database. Create it with the PostgreSQL
   **Create user** action (`--create-database=false`), then grant the privilege
   in the service's shell:
   ```sh
   abcli --namespace <slug> service exec <postgres-service> -- psql -U postgres -c 'ALTER ROLE <user> CREATEDB;'
   ```
   Save the account password. No application database needs to exist.
2. Create a service from **Runtimes → Odoo 20** on the same private network.
   Choose the service's git repository (custom addons at its root load from
   `/srv`), set the entrypoint to `angelbase-odoo`, use port `8069`, and attach
   a volume at `.odoo`.
3. Deploy and complete **Connect database**:
   - Database host: the PostgreSQL service (or a custom private endpoint)
   - Database user: the dedicated account with `CREATEDB` (not `postgres`)
   - Database password
4. Complete **Set database manager password**, and save it.
5. Open **Open Odoo database manager**, enter the saved manager password, and
   create the database and administrator in Odoo, or restore a backup.
6. Odoo redirects to `/odoo` after database creation.

The runtime only stores the PostgreSQL connection and the Odoo database-manager
password. It does not ask for a database name or Odoo administrator credentials.

Use a PostgreSQL service dedicated to this Odoo instance. Odoo starts with
`list_db = True` and without a `db_name` or `dbfilter` so the database manager
can create the first database. Depending on the supplied account's privileges,
the manager may see other databases on the same PostgreSQL service. A dedicated
service is the simplest isolation boundary.

## How it starts

The entrypoint waits on the `.odoo` volume for a saved connection. It then writes
`/srv/.odoo/odoo.conf` and starts Odoo without a database. The login page and
`/web/database/manager` are served; there is no browser installer from this
runtime itself.

The runtime uses an isolated Python venv. `pkg` supplies the FreeBSD toolchain,
native libraries, Node 24, and the `uv` binary. The build creates a wheelhouse
with pip, installs it offline with `uv pip install`, then installs Odoo itself
into the venv with uv, so `venv/bin/odoo` is the application entrypoint. Node
includes the global `rtlcss` and `less@3.0.4` tools Odoo uses for assets. An
official Rust nightly from rustup builds the Rust-backed packages. The catalog
pins the Odoo source commit and the build records it in `CORE_COMMIT`; a weekly
workflow advances the pin when `odoo/odoo` branch `20.0` moves.

The build applies one narrow FreeBSD source patch: Odoo's timezone list uses
`zoneinfo.available_timezones()`, which includes FreeBSD's invalid `Factory`
entry. Odoo's monkeypatched `ZoneInfo` raises `ValueError` instead of
`LookupError`, so the base module fails while building its timezone
selection. The build suppresses `ValueError` for that validation only; the
invalid zone is excluded from the list.

| Path | Purpose |
| --- | --- |
| `/usr/local/odoo-20/src/odoo` | Odoo git checkout and community addons |
| `/usr/local/odoo-20/venv` | Isolated Python 3.12 venv; installed Odoo package and dependencies |
| `/usr/local/odoo-20/venv/bin/odoo` | Installed Odoo entrypoint |
| `/usr/local/odoo-20/CORE_COMMIT` | Exact Odoo commit used by this build |
| `/usr/local/odoo-20/CORE_VERSION` | `20.0` |
| `/usr/local/share/angelbase/odoo/CORE_COMMIT_PIN` | Pinned `odoo/odoo` commit the build checks out |
| `/usr/local/bin/wkhtmltopdf` | PDF renderer |
| `/srv/.odoo/odoo.conf` | Runtime configuration, mode 0600 |
| `/srv/.odoo/.angelbase-odoo.json` | Saved connection, mode 0600 |
| `/srv/.odoo/filestore/<database>` | Attachments for the Odoo database |
| `/srv/.odoo/sessions` | Sessions |

`addons_path` includes `/srv`, the service's read-only release repository, so
custom Odoo modules committed there are loaded. Data stays on `/srv/.odoo`;
never write data into the service repository.

The database-manager password is stored only as Odoo's `pbkdf2_sha512` hash.
Odoo's database manager can change it; the new hash is written to
`/srv/.odoo/odoo.conf` and preserved on restart. Re-entering the password in
**Connect database** rotates it.

## Backups

Use the Odoo database manager to back up the database, and preserve the matching
`/srv/.odoo/filestore/<database>` directory plus `/srv/.odoo/odoo.conf` and
`/srv/.odoo/.angelbase-odoo.json`. The configuration files contain private
credentials. Restoring a backup requires the same database name so the filestore
path matches.

## Builds and upgrades

The catalog pins one `odoo/odoo` `20.0` commit in
`/usr/local/share/angelbase/odoo/CORE_COMMIT_PIN`. The weekly catalog workflow
resolves the branch head and advances the pin when it changes; the pin file is
part of the runtime definition, so a new commit queues a template build. The
build fetches exactly that commit and records it in `CORE_COMMIT`. If the pin is
empty, the build falls back to the branch head.

A new commit can require an Odoo module/schema update. This runtime does not
expose an automatic upgrade action. Before enabling automatic promotion for
Odoo, run the required upgrade with the Odoo tooling and keep a database backup.
Do not assume a newer image can start an older database without an update.
