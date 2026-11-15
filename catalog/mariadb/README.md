# mariadb

MariaDB 11.8 uses `base-15-1-r5` and runs as the service account (UID 1000).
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

`runtime.rpc` is `/usr/local/libexec/angelcloud-svc-rpc`. It invokes the password
helper under FreeBSD `lockf`, always as UID 1000. Password input travels through
stdin, then OpenSSL computes MariaDB's native password verifier. A private FIFO
carries the intermediate binary digest, so neither `/dev/stdin` nor `/dev/fd` is
needed. Only validated hashes enter SQL; plaintext passwords never enter SQL,
arguments, credential environment variables, files, activity or execution logs.
The helper reports fixed phase diagnostics instead of raw application output.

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

Apply/build r5 first if necessary, then apply/build this runtime and redeploy the
service. The existing Actions UI and protocol support the descriptor.

## Validation

```sh
python3 -m unittest -v test_mariadb_rpc.py
# Optional real MariaDB 11.8 checks; requires an available image and Docker engine:
ANGELCLOUD_MARIADB_IMAGE=mariadb:11.8 python3 -m unittest -v test_mariadb_rpc.py
```

The opt-in integration test creates and removes an isolated container with
in-memory database storage. It verifies first setup without an exposed port,
local identity authentication, root TCP credentials, password rotation without
restart, legacy authentication upgrades, existing data preservation, and absence
of plaintext passwords from query logs. Ordinary test runs never start the
container engine or pull images. A FreeBSD MariaDB 11.8 jail check remains a
rollout check.

References: [Unix-socket authentication](https://mariadb.com/docs/server/reference/plugins/authentication-plugins/authentication-plugin-unix-socket),
[MariaDB initialization](https://mariadb.com/docs/server/clients-and-utilities/deployment-tools/mariadb-install-db).
