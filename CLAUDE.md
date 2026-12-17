# Runtime configuration

This repository is the runtime catalog for angelbase, a PaaS that runs each
service in a FreeBSD jail. `catalog/` is the complete editable runtime
configuration. Read [README.md](README.md) for `runtime.py validate`, `plan`, and
`apply`. Each runtime has `runtime.json`
with ordered references to rootfs files, setup scripts, example code and icons.
Preserve explicit array order and exact script contents. Runtime/pool relations
use names. Never put credentials in this tree.

## Add or change a runtime

Copy a similar directory under `catalog/` and set `runtime.name` to its directory
name. Keep packages, parent, service/application settings, environment requirements,
and presentation fields in `runtime.json`. File contents live under `rootfs/`;
register each file's source, target path, mode and owner in the manifest's `files`
array. Setup command order comes from `setup_commands`, not filenames. Fixed
variables live in `runtime.envs`. Service-supplied variables live in `runtime.required_envs`.
Advisory placement rules live in `runtime.requirements`. `private_network` asks for a private network. `services` names runtimes that network should already contain. The console can ignore them. The API does not enforce them.

Use a parent base for a child runtime; pools must exist on the target. Use absolute
paths in smoke tests: their PATH may not include `/usr/local/bin`. Use RPC
actions for initial account/password setup and later account changes; environment
variables configure process behavior. Keep runtime-specific notes
in that directory's README.md; only explicitly referenced assets are imported.

Run local validation and tests from the repository root:

```sh
python3 runtime.py validate catalog
python3 -m unittest discover -s tests -t .
```

Tests live in `tests/` and import the root modules (`runtime`, `update_versions`,
`rebuild_runtimes`) and `tests.runtime_test_support`. Then inspect a read-only
plan. Apply only within
the user's authorized scope. Applying requires `--write`, can queue template builds,
and does not roll back deployed services. Runtime versions and operational state
stay in PocketBase. The daily `Update runtimes` workflow syncs the default branch
to the hosted platform, so a merged change is applied by its next run.

## Service templates

`templates/<name>/template.json` creates several connected services from the
console. See [README.md](README.md#service-templates). Renaming or removing an
operation, field, table or column can break one: run
`python3 templates.py validate` after changing a descriptor.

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

`/usr/local/bin/angelbase-<name>`, mode `0755` in the `runtime.json` file metadata. `#!/bin/sh` and `set -eu`. FreeBSD `/bin/sh`. No bash.

- `PORT` comes from the service. Default to the port the application usually uses.
- Listen on all IPv4 addresses. Another service on the private network connects by IP and port. Private means no public URL. It still needs a password.
- First start initializes the data directory. A later start must not initialize again.
- Process configuration secrets may come from environment variables. RPC account/password inputs arrive as JSON on stdin; do not turn them into required environment variables. Prefer stdin pipes over temporary credential files and keep secrets out of argv except for the documented PocketBase CLI exception.
- If init can stop halfway, the next start has to be able to retry. A marker written before the password is set will skip the password forever. On failure, remove only the data directory this start created, and only when that path is under `/srv/data`.
- Escape values that land in SQL or shell. A password can contain quotes, backslashes, and `$()`.
- `exec` the server so it is the process the jail signals.
- Prefer flags over the package `my.cnf` when that file points at read-only paths (`datadir`, socket, pid file, user). `--no-defaults` on the server, and a client-only config in the template, so the console client still finds the socket.

## Runtime management RPC

Read [RPC authoring and jail constraints](RPC.md) before adding or changing an
adapter. It is the complete adapter-side contract; the backend, runner and
frontend implement the other sides.

- Runtime tests load the Lua SDK from the parent declared in the runtime manifest.
  Keep deployed base revisions intact. `runtime.rpc` points to its interpreted Lua
  executable, normally `/usr/local/libexec/angelbase-svc-rpc`, mode `0755`.
  Register the executable, descriptor and helper modules in `runtime.json.files`.
- Shared modules live under `/usr/local/share/angelbase/lua`. The entrypoint
  uses `/usr/local/bin/lua54`; do not install another language runtime for RPC.
- Keep four CLI verbs: `describe`, `inspect`, `read`, `invoke`, protocol 1.
  Requests arrive on stdin. IDs are JSON object keys, not separate `id` fields.
- `operations` describes forms or `type: "message"` instruction cards; top-level
  `tables` describes read-only data. Message cards declare a `link` with `label`
  and service-relative `path`, have no fields/read/invoke handler, and stay visible
  in Actions. With `post_install: true`, Continue acknowledges the instructions;
  opening the link does not advance the step or prove application setup succeeded.
  `hidden: true` operations are excluded from standalone Actions and post-install
  and require a declared table context to execute. Do not use `table_only`.
- `post_install: true` selects a subset of visible Actions operations. Setup
  actions remain available in Actions afterward; support password rotation.
- Table header `actions` and `row_actions` reference operation keys. `bind` maps
  immutable input fields to columns. Resolve targets by opaque row ID/revision;
  reject caller-supplied bound values and recheck identity before mutation.
- All commands run as UID 1000, including discovery and reads. Actions/Shell can
  run while the cell is starting. Expose setup readiness separately from listener
  readiness; do not require TCP readiness before first-install configuration.
- Use `angelbase.process.run(argv, stdin)` for suppressed output and
  `capture(argv, stdin, max_bytes)` for bounded, validated reads. Use absolute
  executables and literal argv; never interpolate inputs into shell source.
- Emit controlled progress/final errors on stdout, never raw child output or
  credentials. API invokes use the backend run/activity pipeline automatically;
  adapters have no activity credentials and emit no separate completion events.
- A `service` field carries a private `hostname:port` string, with an optional
  runtime-name filter. Backend checks enforce the same namespace/private network;
  selection neither retrieves credentials nor calls another service. Required-env
  metadata can use the same selector for permanent connection configuration.
- WordPress uses lighttpd and shares the PHP extension list with both standalone
  PHP runtimes. Keep permalink routing, HTTP hardening and the database gate in its Lua request handler.
  Core/config are read-only; the wp-content volume intentionally holds interpreted
  PHP plugins/themes plus uploads. Keep native executables and RPC helpers in
  the image. Never install a MariaDB server in the WordPress image.
- Environment variables remain configuration, not a substitute for account
  creation, password changes, installation or other management operations.

## Jail pitfalls to account for

The jail is deliberately minimal; do not assume a desktop FreeBSD or Linux
process environment. [RPC.md](RPC.md#minimal-jail-pitfalls) documents the tested
workarounds and a credential-free diagnostic command.

- `/dev` may contain only `null`, `random`, `urandom` and `zero`. Do not depend on
  `/dev/stdin`, `/dev/stdout`, `/dev/stderr`, `/dev/fd/0`, `/dev/tty` or `/dev/shm`.
  Inherited descriptors 0/1/2 still work; use stdin, shell redirection or pipes.
- A tool requiring a password *path* needs a private FIFO, not `/dev/stdin`.
  Use `umask 077`, a private temporary directory, a background writer and traps
  that kill/reap the writer and remove temporary resources on every exit path.
- Put sockets/PIDs/locks under an application-owned directory in `/tmp`, not
  root-owned `/var/run`. Persistent data belongs on the attached volume.
- `/srv` and the jail root are read-only; volumes are `noexec,nosuid`. Install
  runtime executables into the template at build time. Never run a script from
  the data volume. `/tmp` and `/var/tmp` are temporary per-cell scratch.
- Use FreeBSD `/bin/sh`, not Bash or GNU-only flags. Check one command at a time
  with `command -v`; multiple names failed in the service shell we tested.
- A passing Linux/container test does not validate FreeBSD jail devices, peer
  authentication, `lockf`, shared memory or permissions. Include child smoke
  checks and verify the real jail as UID 1000.
