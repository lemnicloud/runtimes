# mariadb

MariaDB 11.8 uses `base-15-1-r9` and runs as the service account (UID 1000).
Mount a volume at `/srv/data`. `MARIADB_DATADIR` defaults to `/srv/data/mysql`
and must stay under `/srv/data`, without `..` in the path.

## Administrator password

**Set admin password** appears during post-install and stays available in Actions.
It manages the fixed `root` administrator, with one `password_random` field and
no username customization. Generation produces 20 characters using lowercase,
uppercase, digits and symbols. Manually entered passwords must have 8–1024
characters and no NUL or line breaks. Save the password before submitting;
the form clears it after execution.

A fresh service waits without opening TCP. The first password submission creates
MariaDB system tables in a private staging directory, starts a temporary server
with networking disabled, and sets the root password before publishing the data
directory and starting the normal server. Existing data is never removed or
reinitialized. Failed setup cleans up only its staging directory. Skipping setup
leaves a new service waiting until you return to Actions.

Later submissions change the password without restarting or reinitializing the
database and without asking for the old password. All existing `root` host
accounts receive the same password; `root`@`%` is created when needed for private
network clients. The local root account also retains socket authentication for
the service account. MariaDB's install tool creates a local socket-authenticated
service-account administrator for bootstrap access as well.

`runtime.rpc` is `/usr/local/libexec/angelbase-svc-rpc`. It invokes the password
helper under FreeBSD `lockf`, always as UID 1000. Password input travels through
stdin, then OpenSSL computes MariaDB's native password verifier. A private FIFO
carries the intermediate binary digest, so neither `/dev/stdin` nor `/dev/fd` is
needed. Only validated hashes enter SQL; plaintext passwords never enter SQL,
arguments, credential environment variables, files, activity or execution logs.
The helper reports fixed phase diagnostics instead of raw application output.

## Users and databases

Actions now includes two read-only tables. Their forms are hidden operations opened
from table buttons or row menus, with the existing shared Actions UI:

- **Database users** shows Username. **Create user** accepts a username and a
  generated or manually entered password, plus **Create matching database**
  (enabled by default). Rows provide **Change password** and **Delete user**.
- **Databases** shows Database name. **Create database** accepts a name and an
  optional existing username to grant access. **Delete database** requires the
  explicit data-loss checkbox.

Host is fixed, with no host input or column. MariaDB uses **`%`**, the SQL
wildcard equivalent of `*`, for accounts created and managed here. The users table
lists wildcard-host accounts only; local bootstrap accounts remain separate.
New users receive no global privileges or GRANT OPTION. A matching database, or
an explicit grant during database creation, grants that account privileges only
on the literal database name. `%` and `_` in names are escaped in GRANT patterns.
MariaDB has no PostgreSQL-style database owner.

Deleting a user removes its account and grants, preserving every database and its
data. Deleting a database preserves accounts; MariaDB retains database privilege
entries, so recreating that name may restore access for previously granted
accounts. The adapter never terminates connections: active sessions block user
or database deletion. System schemas, root/administrative accounts and unsupported
authentication plugins cannot be changed through row actions. Set admin password
continues to manage root during setup and afterward.

### Row identity and partial failures

MariaDB accounts have no PostgreSQL-style stable OID. Each user created here gets
a unique, privilege-free `ac_rpc_<random>` marker role. Each database created here
gets a unique `ac_rpc=<random>` schema comment. Keep these markers intact: opaque
row IDs and public-metadata revisions reject stale forms after replacement or
renaming. Existing unmarked accounts/schemas are visible but read-only; manage
those in Shell. The adapter does not adopt existing objects automatically.

Mutations take a MariaDB advisory lock and recheck identity/protection in the
same connection before executing DDL. This coordinates Actions calls. Independent
superuser DDL must not race Actions: MariaDB DDL implicitly commits, and the
advisory lock does not constrain external clients. Do not copy marker roles or
schema comments onto other objects.

New accounts remain locked until their requested database and grants are ready.
If creation fails before a database was made, the known new account and marker
are cleaned up. A later failure preserves the database and locked account and
reports `execution_unknown`, requiring inspection before retrying. Existing
accounts/data are never overwritten to resolve a duplicate. Passwords are hashed
locally through stdin before SQL is sent; table reads and mutation errors expose
neither plaintext credentials nor password hashes.

Usernames support up to 128 BMP characters. Database names support up to 64 BMP
characters without dots, slashes, backslashes or trailing spaces. Creating a
matching database also applies the database-name restrictions to the username.
System names and the reserved marker prefix are rejected.

## Connections and upgrades

MariaDB listens on all IPv4 addresses, port `PORT` or 3306. Its socket is
`/tmp/mariadb/mariadb.sock`, inside a directory restricted to the service account.
The shell exports `MYSQL_UNIX_PORT` for that socket, `MYSQL_TCP_PORT` from `PORT`,
and disables client history. Client defaults select `root` and the same socket;
there is no password-bearing temporary defaults file. The server uses
`--no-defaults`, native AIO is disabled, hostnames are not resolved, and logs go to
stderr.

MariaDB 11.8's `unix_socket` identity mapping lets the service account connect
locally as `root` without keeping an old password. TCP still requires the root
password. Startup adds this mapping while preserving the existing localhost
native-password hash. If an older runtime left empty-password root host accounts,
those accounts inherit that existing localhost hash to remove passwordless
network access; other non-empty root hashes remain unchanged until the action
sets a new password. Existing tables and non-root accounts are preserved.
Custom authentication plugins on an existing local root account require manual
migration to the supported native-password/socket configuration.

The previous required `MARIADB_ROOT_PASSWORD` initialization variable is replaced
by Actions. Its value is not consumed by the new runtime. Configuration variables
remain separate from submitted credentials:

| Variable | Default | Meaning |
|---|---|---|
| `MARIADB_DATADIR` | `/srv/data/mysql` | Persistent data directory under `/srv/data` |
| `PORT` | `3306` | TCP listen port |

Apply/build r9 first if necessary, then apply/build this runtime and redeploy the
service. The existing table-capable backend, runner, frontend and r9 support this descriptor;
this change only needs a new MariaDB runtime build and service redeployment.

## Validation

```sh
python3 -m unittest -v tests.test_mariadb_rpc
# Optional real MariaDB 11.8 checks; requires an available image and Docker engine:
ANGELBASE_MARIADB_IMAGE=mariadb:11.8 python3 -m unittest -v tests.test_mariadb_rpc
# Real table lifecycle and failure recovery, using Lua-posix as UID 1000:
docker build -t angelbase-mariadb-tables-test:11.8 tests/mariadb-tables
ANGELBASE_MARIADB_TABLES_IMAGE=angelbase-mariadb-tables-test:11.8 python3 -m unittest -v tests.test_mariadb_tables
```

The opt-in integration test creates and removes an isolated container with
in-memory database storage. It verifies first setup without an exposed port,
local identity authentication, root TCP credentials, password rotation without
restart, legacy authentication upgrades, existing data preservation, and absence
of plaintext passwords from query logs. Ordinary test runs never start the
container engine or pull images. A FreeBSD MariaDB 11.8 jail check remains a
rollout check. The table suite also checks wildcard-host login, password rotation,
literal grants, database lifecycle, protected/unmanaged rows, stale identities,
pagination, active sessions, injected DDL failure cleanup and partial creation.

References: [Unix-socket authentication](https://mariadb.com/docs/server/reference/plugins/authentication-plugins/authentication-plugin-unix-socket),
[MariaDB initialization](https://mariadb.com/docs/server/clients-and-utilities/deployment-tools/mariadb-install-db).
