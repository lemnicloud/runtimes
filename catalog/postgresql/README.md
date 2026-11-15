# postgresql

PostgreSQL 18 uses `base-15-1-r3` and runs as the service account (UID 1000).
Mount a volume at `/srv/data`. `PGDATA` defaults to `/srv/data/pgdata`.

## First start and Actions

On an empty volume, the entrypoint stays alive in a wait loop. PostgreSQL does
not listen on TCP or a Unix socket until setup finishes. Actions and Shell can
attach to the starting cell; deployment readiness still waits for PostgreSQL's
port. Skipping setup leaves the service waiting until you return to Actions.

The post-install page offers **Set up PostgreSQL**:

- Username is a text field with default and placeholder `postgres`. Clearing it
  or omitting it uses `postgres`. A custom username can use up to 63 bytes and
  cannot contain NUL/line breaks or start with the reserved `pg_` prefix.
- Password uses `password_random`, a 20-character generated password drawn from
  lowercase/uppercase letters, digits and symbols. A manually entered password
  must have 8–1024 characters and cannot contain NUL or line breaks.

The RPC script is `/usr/local/libexec/angelcloud-svc-rpc`. It invokes the
initializer under FreeBSD `lockf`, as UID 1000. The password arrives on stdin, then reaches initdb through a private mode-0600
FIFO in `/tmp/postgres`; no plaintext password file, argument or
credential environment variable is created. Application output is suppressed.
The initializer builds a cluster in a private staging directory on the volume,
then publishes the completed cluster by rename. Failed initialization does not
publish a partial cluster. Existing data is never overwritten or reinitialized.
It waits for the Unix listener before reporting success, which advances setup.
The operation remains visible in Actions but is unavailable once initialized.

Existing volumes start directly, retaining their roles and passwords. The old
`POSTGRES_PASSWORD`/`POSTGRES_USER` initialization mechanism is replaced by Actions;
these variables are no longer required or consumed for new initialization.
`POSTGRES_USER` is only a shell fallback for older clusters without username
metadata. Updating the runtime does not rotate existing database credentials.

## Connections and shell

The server listens on all TCP interfaces, port `PORT` or 5432, and creates its
Unix socket in `/tmp/postgres`. That directory is private to UID 1000. New clusters
use SCRAM-SHA-256 for both local-socket and TCP connections, including IPv4/IPv6.
Existing clusters keep their authentication files. Logs go to stderr and shared
memory uses `sysv`.

The login profile always exports `PGHOST=/tmp/postgres`, `PGPORT`,
`PGDATABASE=postgres` (unless already configured), and the initial administrator
name from non-secret metadata in the volume. `psql` prompts for the password;
no password is persisted in the shell profile. History is disabled.

| Configuration | Default | Meaning |
|---|---|---|
| `PGDATA` | `/srv/data/pgdata` | Persistent cluster directory |
| `PORT` | `5432` | TCP port and Unix socket suffix |
| `PGUSER` | Initial administrator | Optional shell connection override |
| `PGDATABASE` | `postgres` | Default shell database |

Deploy the updated backend, runner and frontend before applying this descriptor:
`placeholder` is carried through the typed runner API. Apply/build r3 first if it
is not already ready, then apply/build PostgreSQL and redeploy the service.

The [PostgreSQL initdb documentation](https://www.postgresql.org/docs/18/app-initdb.html)
describes initialization and authentication options; the
[libpq environment documentation](https://www.postgresql.org/docs/18/libpq-envars.html)
describes the shell connection variables.

The initializer does not require `/dev/stdin` or `/dev/fd`, which are absent in
minimal service jails. Its private FIFO and background writer are cleaned up on
success and ordinary failure, including an initdb failure before it opens the
pipe. The regression test rejects password inputs that are not named pipes.
Failures report a fixed explanation for the last setup phase (launch, storage,
pipe, initdb, publication or server readiness), never raw application stderr.
