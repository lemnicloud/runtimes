# Runtime configuration

`catalog/` contains the complete runtime configuration exported from production,
including disabled bases, packages, inheritance, service defaults, environment
requirements, presentation, icons, example code, files, and setup scripts.
Edit this catalog for future changes. Runtime-specific notes live alongside the
configuration in each runtime’s README.md and are not imported.

Each runtime is a directory:

```text
catalog/node-24/
  runtime.json          complete configuration, file metadata, ordered references
  rootfs/               template files, when present
  setup/000.sh          setup commands, when present
  examples/source.txt   example source code, when present
  examples/build.sh     example build script, when present
  icon.svg              original icon (also supports PNG and WebP)
```

`runtime.json` stores parent and pool **names**, rather than database IDs. Runtime
names must match their directories. Arrays retain database order; scripts and
source files retain exact bytes, including their trailing newlines. Environment
values stay in JSON so multiline values and literal quotes round-trip correctly.
The file metadata list controls installation order, modes and owners; host file
permissions are not used. Only explicitly referenced assets are imported.

From this directory:

```sh
# No credentials or network required.
python3 runtime.py validate catalog
python3 -m unittest discover -v

# Prompts privately for the password. Authenticates against _superusers.
python3 runtime.py plan catalog

# Apply the displayed changes through the existing record API and validation hooks.
python3 runtime.py apply catalog --write

# Target only PHP; no temporary catalog is needed.
python3 runtime.py plan catalog/php-8-apache
python3 runtime.py apply catalog/php-8-apache --write

# Refresh into a NEW directory; compare with catalog before replacing it.
python3 runtime.py pull /tmp/angelcloud-runtime-refresh
```

`validate`, `plan`, and `apply` accept either the whole catalog or one runtime
directory containing `runtime.json`. When selecting one runtime, its parent must
already exist on the target.

The superuser email defaults to `syahrial@lemniskett.moe`; use `--email` to
override it. Use `--url` for another backend. Automation can supply `ANGELCLOUD_TOKEN` or
`--password-file /private/path`. Credentials are never written into the catalog.
Plans print names and changed field names, not environment values or script contents.

Applying preserves existing record IDs and does not delete remote runtimes absent
locally. Bases are created before children, and parent/pool names are resolved on
the target. Pools must already exist. Configuration writes use the existing
PocketBase API, so validation, hashing and template queueing still apply. A
configuration rollback is an earlier Git checkout followed by plan/apply; it does
not roll back deployed services or restore historical runtime-version records.

Apply is sequential, not transactional across the catalog: if a request fails,
earlier successful writes remain applied. Rerun plan to inspect the remaining
changes. Production writes were not exercised during this initial export.

The tool checks the server schema and refuses unrecognized fields rather than
silently dropping configuration. The initial live export includes
`compiled_default`, `target_binary_example`, and `target_binary_example_editor`,
which are absent from this workspace's backend migrations. Conversely, the live
schema has no `audit_policy`; it is supported when a target exposes it. Plans
require a manifest whose fields match its target schema.

Operational state (`runtime_versions`, hashes, build status, snapshots, record IDs,
and timestamps) stays in the database. See
[the design notes](../docs/runtime-versioning.md) for the boundary and verification.

## Lua management operations and r3

`catalog/base-15-1-r3` pins Lua 5.4, POSIX bindings and the shared RPC library with `password_random` support.
PocketBase, PostgreSQL and MariaDB now declare `runtime.rpc` and use r3. Other runtime definitions
keep their existing base. An empty `rpc` means no management operations.

Deploy the backend migration and capable runners before applying these catalog
changes. Apply r3 first, wait for it to build, then apply the child application and deploy a
new service release. The detailed [rollout and authoring guide](../docs/service-operations.md)
covers UID 1000 execution, the protocol, UI behavior and activity logging.
Nothing in this local change has been applied to production.

Additional checks:

```sh
python3 -m unittest discover -v
python3 -m unittest -v test_pocketbase_rpc.py
```

The PocketBase integration test uses the installed CLI with temporary data and
a running local server. It verifies creation, duplicate rejection and authentication
with the original password. It skips when the local CLI is unavailable.

PostgreSQL's initial administrator is configured through its post-install action,
not required credential environment variables. Its entrypoint waits without a
listener until initialization completes, then enables TCP and `/tmp/postgres`
sockets. See [the PostgreSQL runtime guide](catalog/postgresql/README.md).

MariaDB also provides a reusable root-password action for post-install and Actions,
with a private Unix socket and no required credential environment variable.
See [the MariaDB runtime guide](catalog/mariadb/README.md) for setup, upgrades,
and the opt-in MariaDB 11.8 integration test.
