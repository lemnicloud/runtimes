# Runtime configuration

`catalog/` is the complete editable runtime configuration. Read [README.md](README.md)
for `runtime.py validate`, `plan`, and `apply`. Each runtime has `runtime.json`
with ordered references to rootfs files, setup scripts, example code and icons.
Preserve explicit array order and exact script contents. Runtime/pool relations
use names. Never put credentials in this tree.

## Add or change a runtime

Copy a similar directory under `catalog/` and set `runtime.name` to its directory
name. Keep packages, parent, service/application settings, environment requirements,
and presentation fields in `runtime.json`. File contents live under `rootfs/`;
register each file's source, target path, mode and owner in the manifest's `files`
array. Setup command order comes from `setup_commands`, not filenames. Fixed
variables live in `runtime.envs`; service-supplied variables in `runtime.required_envs`.

Use a parent base for a child runtime; pools must exist on the target. Use absolute
paths in smoke tests: their PATH may not include `/usr/local/bin`. Required
first-start passwords should be secret and immutable. Keep runtime-specific notes
in that directory's README.md; only explicitly referenced assets are imported.

Run local validation and tests, then inspect a read-only plan. Apply only within
the user's authorized scope. Applying requires `--write`, can queue template builds,
and does not roll back deployed services. Runtime versions and operational state
stay in PocketBase.

## Two times, two users

`setup/` runs as root, in a chroot of the template, while the runtime is built. It has network. It installs into the template. If it fails, the build fails. Use it for a fetched tarball or a symlink. Packages belong in `runtime.json` under `runtime.packages`, not in a setup command.

The entrypoint runs later, as uid 1000 (`svc`), in the cell. It is not root. The account a package adds (`mysql`, `postgres`) is not the account the process runs as. Do not pass `--user` for that account.

## What the cell can write

The jail root is read-only. The process cannot write `/usr/local`, `/var/db`, `/var/log`, or `/etc`.

Writable places:

- the volume, at `/srv/<path>`, owned by uid 1000, `noexec` and `nosuid`. Data only. Never a program.
- `/tmp` and `/var/tmp`

`/var/run` is mounted and root-owned. `svc` cannot put a socket, pid file, or log there. A FreeBSD package path such as `/var/run/mysql/mysql.sock` will not work. Use `/tmp`.

There is no `/dev/stdout`. Logs are the process's own stderr, or a fifo the script drains. Do not set a log path to `/dev/stderr`.

`/srv` is the release tree and is read-only. An application has no repository. Its data is on the volume. Exit if that volume is missing. Postgres and MariaDB use `/srv/data` and say to attach a volume at `data`.

## Start scripts

`/usr/local/bin/angelcloud-<name>`, mode `0755` in the `runtime.json` file metadata. `#!/bin/sh` and `set -eu`. FreeBSD `/bin/sh`. No bash.

- `PORT` comes from the service. Default to the port the application usually uses.
- Listen on all IPv4 addresses. Another service on the private network connects by IP and port. Private means no public URL. It still needs a password.
- First start initializes the data directory. A later start must not initialize again.
- A secret comes from the environment, or from a `0600` file that is removed afterwards, including when init fails. Never put it on argv.
- If init can stop halfway, the next start has to be able to retry. A marker written before the password is set will skip the password forever. On failure, remove only the data directory this start created, and only when that path is under `/srv/data`.
- Escape values that land in SQL or shell. A password can contain quotes, backslashes, and `$()`.
- `exec` the server so it is the process the jail signals.
- Prefer flags over the package `my.cnf` when that file points at read-only paths (`datadir`, socket, pid file, user). `--no-defaults` on the server, and a client-only config in the template, so the console client still finds the socket.

## Runtime management RPC

`runtime.rpc` is the absolute path of the child runtime's Lua management executable;
empty means unsupported. Shared Lua modules live in base r2 under
`/usr/local/share/angelcloud/lua`. Every command must run as UID 1000. Keep JSON
inputs/credentials on stdin, use `angelcloud.process` for argv-based execution,
and emit safe protocol events rather than raw application output. All operations
appear in Actions; `post_install: true` selects the creation setup subset only.
See ../docs/service-operations.md for the contract and deployment order.

PocketBase management specifically uses the native `superuser create` command,
whose CLI requires positional email/password arguments. This is an explicit
exception to the stdin-only child-credential guideline: keep RPC input on stdin,
pass literal argv without a shell, suppress child output and never persist the
credentials. Its RPC executable lives under `/usr/local/libexec/`.
