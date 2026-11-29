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

# Uses ../passwd when present, otherwise prompts. Authenticates against _superusers.
python3 runtime.py plan catalog

# Apply the displayed changes through the existing record API and validation hooks.
python3 runtime.py apply catalog --write

# Target only PHP; no temporary catalog is needed.
python3 runtime.py plan catalog/php-8-apache
python3 runtime.py apply catalog/php-8-apache --write

# Refresh into a NEW directory; compare with catalog before replacing it.
python3 runtime.py pull /tmp/angelcloud-runtime-refresh
```

Repoint every non-base runtime in a local catalog to an enabled local base:

```sh
python3 runtime.py rebase catalog base-15-1-r7 --dry-run
python3 runtime.py rebase catalog base-15-1-r7
```

`rebase` updates only `runtime.parent` in non-base manifests, including disabled
runtimes. Base manifests and referenced assets stay unchanged. It validates the
target and all child pool memberships before writing; already-current runtimes
are skipped. This is offline and edits local files immediately unless --dry-run
is supplied. Review the diff, then use the existing plan/apply commands to sync.

`validate`, `plan`, and `apply` accept either the whole catalog or one runtime
directory containing `runtime.json`. When selecting one runtime, its parent must
already exist on the target.

The superuser email defaults to `syahrial@lemniskett.moe`; use `--email` to
override it. Use `--url` for another backend. Automation can supply `ANGELCLOUD_TOKEN` or
`--password-file /private/path`. Without either override, `../passwd` relative to
the current working directory is used when present; otherwise the CLI prompts
privately. An explicit password-file path takes precedence over the default, and
a missing explicit file fails rather than silently prompting. Credentials are
never written into the catalog.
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

## Automatic runtime updates

The [`Update runtimes` workflow](.github/workflows/runtime-updates.yml) runs daily
and can also be dispatched on the default branch. It checks the primary software
version, validates and tests the catalog, commits changed manifests, and syncs
the committed catalog through PocketBase. It checks the remote plan even if Git
has no changes, so another run can finish an interrupted sync.

Deploy the backend migration for `runtimes.version` before enabling the workflow.
Set the repository variables `ANGELCLOUD_URL` and `FREEBSD_PORTS_BRANCH` (`latest`
or `quarterly`, matching the FreeBSD 15.1 amd64 runners), and set the
`ANGELCLOUD_TOKEN` secret to a PocketBase superuser token for that backend. The
workflow token needs permission to push commits to the default branch.

Package discovery runs the upstream `pkg` client on Ubuntu. The workflow builds
it on a cache miss and saves the binary after a successful query, keyed by the
Ubuntu release, architecture, compiler, and build script. The client verifies
the FreeBSD repository signature and uses `pkg` version ordering for revisions
and epochs. The FreeBSD runners install the packages during template builds.

`runtime.version` stores the primary version as dotted numbers. Setup scripts
add upstream tag prefixes when constructing download URLs, and package pins
keep their full FreeBSD revisions and epochs. For downloads, a top-level
`sha256` pins the archive. The sync tool exports them as `VERSION` and
`VERSION_SHA256` for setup scripts. PocketBase and Vaultwarden follow the
published Lemnicloud FreeBSD releases. WordPress core is pinned and WP-CLI
follows stable. Direct `pkg` runtimes pin the primary package and resolve
companion packages, including npm and Yarn, at build time.

The shared FreeBSD base uses its existing catalog revision and `freebsd_release`.
Its package names stay unversioned, so a base build uses regular `pkg install`
to resolve the latest packages in the runner's configured repositories. Base
revisions and child rebases are managed manually. Sync waits for ready
builds in the configured pools. Stay Current can roll eligible services forward
as soon as a template is ready. Config sync retries resume unapplied changes.
A failed build for an already-applied definition requires operator intervention.

## Lua management operations and the base

The active base pins Lua 5.4, POSIX bindings and the shared RPC library with `password_random` support.
PocketBase, Pocket ID, PostgreSQL and MariaDB declare
`runtime.rpc`; other applications can opt in as needed. An empty `rpc` means no management operations.

Deploy the backend migration and capable runners before applying these catalog
changes. Apply the active base first, wait for it to build, then apply the child application and deploy a
new service release. The detailed [rollout and authoring guide](../docs/service-operations.md)
covers UID 1000 execution, the protocol, UI behavior and activity logging.
For adapter development in this repository, read [RPC authoring and jail
constraints](RPC.md) and the [contributor instructions](CLAUDE.md).
Applying runtime definitions is separate from deploying backend/runner/frontend
binaries and from redeploying services.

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

## Pocket ID setup instructions

Pocket ID exposes a `type: "message"` operation in Actions and post-install with
an **Open Pocket ID setup** link to the service's `/setup` path. The frontend
resolves the current public HTTPS address; the runtime never supplies a hostname.
The link opens a new tab. Continue acknowledges the instructions and advances the
setup timeline; it does not assert that account setup completed in Pocket ID.
This message has no fields or invoke handler and creates no RPC execution record.

Deploy the message-capable backend, rebuilt runner and frontend first, then
apply/build `catalog/pocketid` and redeploy. The existing r7 base is sufficient.
See [RPC.md](RPC.md#message-operations-and-application-setup-links) for authoring.

## PostgreSQL Actions tables

The active base provides read-only table reads, contextual row
operations, strict duplicate-key checks and bounded process capture. PostgreSQL
shows Database users in Actions, with Create user in the header and Change
password/Delete user on eligible rows. User creation includes a **Create matching
database** boolean, enabled by default; the database has the same name and is
owned by the new role. Turn it off to create only a user. The postgres
administrator remains protected and uses Set admin password. A separate
**Databases** table displays Database name and Owner, with Create database and
confirmed Delete database actions. Deletion preserves the owner role and refuses
system/template databases and active connections. See the
[database management guide](catalog/postgresql/README.md#database-management).

Deploy the table-capable backend **and rebuilt runner**, then frontend. Apply
the active base with `--write`, wait for the base to build ready, apply
`catalog/postgresql --write`, wait for the child build, and redeploy services.
The `hidden` operation flag requires the base SDK; applying files alone does not update existing cells.
PocketBase keeps its standalone setup action. MariaDB also uses the existing
table contract; see below.

Local contract tests run with `python3 -m unittest test_lua_rpc_tables test_postgresql_rpc`. For native PostgreSQL 18 and Lua-posix tests:

```sh
docker build -t angelcloud-postgres-tables-test:18 tests/postgresql-tables
ANGELCLOUD_POSTGRES_TABLES_IMAGE=angelcloud-postgres-tables-test:18 python3 -m unittest -v test_postgresql_tables
```

The suite creates and removes its own container and temporary database. It covers
literal identifiers/passwords, pagination/direct lookup, target locking,
protected roles, dependencies/active sessions, the matching-database option,
failure cleanup and bounded capture. Statement logs must not contain plaintext
passwords. FreeBSD package/jail checks still need the actual target runner.

The base includes service-field SDK validation, and `process.run`
ignores SIGPIPE while it writes stdin. Build the selected base ready before applying/building its children. Older local base definitions have been removed; apply retains
remote runtimes absent locally, so existing deployed records/snapshots remain untouched.

## MariaDB Actions tables

MariaDB now provides Database users (create, change password, delete) and
Databases (create, confirmed delete), alongside Set admin password. User creation
can create a matching database, enabled by default. Accounts always use wildcard
host `%` (MariaDB's equivalent of `*`), without a host field. Grants apply only to
the requested literal database. User deletion retains database data; database
deletion retains accounts. Existing unmarked objects are listed read-only.

Only apply/build `catalog/mariadb --write` and redeploy to install this addition;
the table-capable backend, runner, frontend and r7 need no changes. See the
[MariaDB guide](catalog/mariadb/README.md#users-and-databases) for identity markers,
partial-failure behavior and native MariaDB 11.8 table tests.

## WordPress and service selectors

[WordPress](catalog/wordpress/README.md) uses lighttpd and PHP-FPM with pinned
read-only core, persistent wp-content, WP-CLI and Lua Actions. MariaDB stays
in a separate private service; the user
creates their own database credentials. A shared service selector chooses the
MariaDB private endpoint in configuration, with namespace/network/runtime checks.
The same field is available to ordinary RPC forms.

WordPress provides post-install installation and dashboard steps, site settings,
a users table and a manual no-field database-upgrade action. Plugin/theme updates
and deployment rollback retain their existing behavior. Full native PHP 8.5/FPM,
lighttpd, WordPress and MariaDB checks are documented in the runtime guide.

Deploy backend, **rebuild/restart runner**, then frontend. Apply/build r7 ready,
then apply/build WordPress and deploy. No production sync is performed by local implementation/tests.
