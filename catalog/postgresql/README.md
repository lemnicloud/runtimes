# postgresql

PostgreSQL 18 uses `base-15-1-r9` and runs as the service account (UID 1000).
Mount a volume at `/srv/data`. `PGDATA` defaults to `/srv/data/pgdata`.

## Administrator password

**Set admin password** appears during post-install and stays available in Actions.
It sets or changes the password for the fixed `postgres` administrator account;
there is no username customization. Its only field is `password_random`, with
20-character generation using lowercase/uppercase letters, digits and symbols.
Manually entered passwords must have 8–1024 characters and no NUL or line breaks.
Copy/save the password before submitting, because the form clears it afterwards.

On a fresh volume, the entrypoint waits without a database listener. The first
password submission initializes a cluster with `initdb -U postgres`, then starts
PostgreSQL and completes setup. Initialization uses a private staging directory
and publishes the completed cluster by rename. Failed initialization does not
publish partial data. Skipping the action leaves a fresh service waiting.

For an initialized cluster, the same action changes the `postgres` password
without reinitializing or restarting the database, and without asking for the
old password. It uses psql's `\password postgres`, which encrypts the password
before sending the role change so plaintext credentials do not enter SQL logs.
The password travels through stdin, never argv, a credential environment variable
or a plaintext disk file. Initial setup uses a private mode-0600 FIFO for initdb,
so `/dev/stdin` and `/dev/fd` are not required. FIFO/writer cleanup covers ordinary
failure and success. Phase diagnostics use fixed messages, not raw application
stderr.

`runtime.rpc` points to `/usr/local/libexec/angelbase-svc-rpc`. Commands run as
UID 1000; changes are serialized with FreeBSD `lockf`. The internal helper
`angelbase-postgres-init` handles both first setup and later password changes.
Actions and Shell may attach while the cell is starting. Deployment readiness
still depends on the database port accepting connections.

## Connections and existing data

The server listens on all TCP interfaces, port `PORT` or 5432, and a Unix socket
in `/tmp` (socket mode 0700). Setup state lives in `/tmp/postgres` (mode 0700).
TCP connections on new
clusters require SCRAM-SHA-256 passwords. The private socket lets only the jail's
service account authenticate as `postgres` using a peer identity map, enabling
password changes and `psql` without retaining the old password.

At startup, a managed local `postgres` peer rule and identity mapping are added
to `pg_hba.conf` and `pg_ident.conf`. Repeated starts replace only these managed
blocks, preserving existing TCP rules and other mappings. Startup preserves existing databases, roles and data. The password action changes
only the fixed administrator password; database removal requires the explicit
Delete database action described below. A legacy
cluster that has only a custom-named administrator must have a `postgres` role
created by its administrator before this action can manage it; roles are not
implicitly renamed or replaced.

The shell exports `PGUSER=postgres` and `PGDATABASE=postgres` by default, with
`PGPORT` following `PORT`; `PGHOST` is unset because the socket directory is
the client default `/tmp`. `PGUSER` and `PGDATABASE` may be overridden for
ordinary client connections. No password is
exported, and history is disabled. The old `POSTGRES_PASSWORD`/`POSTGRES_USER`
initialization mechanism is replaced by Actions. Logs go to stderr and shared
memory uses `sysv`.

| Configuration | Default | Meaning |
|---|---|---|
| `PGDATA` | `/srv/data/pgdata` | Persistent cluster directory |
| `PORT` | `5432` | TCP port and Unix socket suffix |
| `PGUSER` | `postgres` | Optional shell connection override |
| `PGDATABASE` | `postgres` | Default shell database |

Apply/build the updated PostgreSQL runtime and redeploy to install the password
action and local peer rules. The shared r9 base and operation protocol support
this descriptor. Native lifecycle tests verify initial setup, password rotation,
old-password rejection, peer socket access, TCP authentication, plaintext absence
from statement logs, and data/configuration preservation across restart.

References: [psql password command](https://www.postgresql.org/docs/18/app-psql.html#APP-PSQL-META-COMMAND-PASSWORD),
[peer authentication](https://www.postgresql.org/docs/18/auth-peer.html),
[initdb](https://www.postgresql.org/docs/18/app-initdb.html).

## Database management

Actions contains two read-only tables: **Database users** and **Databases**.
Databases displays Database name and Owner. **Create database** is a header action;
**Delete database** is a row action. Both operations use `hidden: true`, so they
have no separate standalone form or post-install step.

Creation takes a database name and an existing owner role (default `postgres`).
It creates only the database, not a new user. Duplicate names are rejected rather
than adopted or overwritten. Names and owners are correctly quoted SQL identifiers;
empty names, NUL/line breaks and names exceeding PostgreSQL's 63-byte limit are
rejected. The `angelbase_drop_` prefix is reserved for deletion coordination.

Deletion permanently removes the selected database and all its contents. The form
shows the immutable selected name, a data-loss description and an explicit
confirmation checkbox, initially unchecked. The owner role is retained. `postgres`,
`template0`, `template1`, custom template databases and pending-deletion names are
protected. Active connections/prepared transactions block deletion; the adapter
never uses FORCE or terminates sessions. User deletion remains separate: transfer
ownership or explicitly delete owned databases before deleting their owner user.

Rows use database OIDs and revisions, with keyset pagination (50/default, 100/max)
and direct OID lookup for binding resolution. The SQL guard rechecks identity,
metadata and protections under a catalog row lock. Because DROP DATABASE must run
outside a transaction, the guarded transaction first renames the exact target to
a random reserved name. The top-level DROP then targets that reserved name rather
than the original name, so a same-named replacement is preserved.

If DROP fails, restore the original name only for the captured OID still under
its reserved name. A conflicting replacement, interrupted command or unsafe
restoration reports `execution_unknown` and preserves remaining data for manual
inspection. Inspect `pg_database` for `angelbase_drop_` names before retrying;
do not initialize over them or delete a replacement. An unresolved staged database
remains visible with its delete action disabled. Runtime creation refuses that
reserved prefix. Concurrent out-of-band superuser DDL still requires operator
coordination; the reserved names are not intended as public connection targets.

The database helper connects as postgres over the `/tmp` socket, as UID 1000, with
an isolated client environment and bounded lock/statement/connect timeouts. It
captures only fixed SQLSTATE/status codes for utility errors; arbitrary server
stderr is not returned. Reads are excluded from namespace activity. Create/delete
reuse the normal accepted RPC invocation event; no row data or SQL is logged there.

Apply/build PostgreSQL and redeploy services to install the descriptor and
`databases.lua`. No new base, backend, runner or frontend feature is required
beyond the existing base hidden/table support. The native PostgreSQL 18 test suite
covers confirmed deletion, owner retention, active connections, system protection,
quoted names, pagination, stale identity, replacement preservation, safe name
restoration and the database-delete/user-delete workflow. See root README.md for
the opt-in Docker test command; actual FreeBSD jail checks remain a rollout step.

References: [CREATE DATABASE](https://www.postgresql.org/docs/18/sql-createdatabase.html),
[ALTER DATABASE](https://www.postgresql.org/docs/18/sql-alterdatabase.html),
[DROP DATABASE](https://www.postgresql.org/docs/18/sql-dropdatabase.html).
