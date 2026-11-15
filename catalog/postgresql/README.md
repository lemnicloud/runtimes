# postgresql

PostgreSQL 18 uses `base-15-1-r3` and runs as the service account (UID 1000).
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

`runtime.rpc` points to `/usr/local/libexec/angelcloud-svc-rpc`. Commands run as
UID 1000; changes are serialized with FreeBSD `lockf`. The internal helper
`angelcloud-postgres-init` handles both first setup and later password changes.
Actions and Shell may attach while the cell is starting. Deployment readiness
still depends on the database port accepting connections.

## Connections and existing data

The server listens on all TCP interfaces, port `PORT` or 5432, and a Unix socket
in `/tmp/postgres` (directory mode 0700, socket mode 0700). TCP connections on new
clusters require SCRAM-SHA-256 passwords. The private socket lets only the jail's
service account authenticate as `postgres` using a peer identity map, enabling
password changes and `psql` without retaining the old password.

At startup, a managed local `postgres` peer rule and identity mapping are added
to `pg_hba.conf` and `pg_ident.conf`. Repeated starts replace only these managed
blocks, preserving existing TCP rules and other mappings. Existing databases,
roles and passwords are retained until the password action is invoked. A legacy
cluster that has only a custom-named administrator must have a `postgres` role
created by its administrator before this action can manage it; roles are not
implicitly renamed or replaced.

The shell exports `PGHOST=/tmp/postgres`, `PGUSER=postgres` and
`PGDATABASE=postgres` by default, with `PGPORT` following `PORT`. `PGUSER` and
`PGDATABASE` may be overridden for ordinary client connections. No password is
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
action and local peer rules. The existing r3 base and operation protocol support
this descriptor. Native lifecycle tests verify initial setup, password rotation,
old-password rejection, peer socket access, TCP authentication, plaintext absence
from statement logs, and data/configuration preservation across restart.

References: [psql password command](https://www.postgresql.org/docs/18/app-psql.html#APP-PSQL-META-COMMAND-PASSWORD),
[peer authentication](https://www.postgresql.org/docs/18/auth-peer.html),
[initdb](https://www.postgresql.org/docs/18/app-initdb.html).
