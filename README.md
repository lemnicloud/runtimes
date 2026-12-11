# angelcloud runtimes

The runtime catalog for **angelcloud**, a self-hosted PaaS that runs every service in its own FreeBSD jail.

A **runtime** is the userland a service runs on: a FreeBSD base plus a language toolchain, or a ready-to-use application such as PostgreSQL. Operators define runtimes as records in the backend's `runtimes` collection. `catalog/` in this repository holds those definitions as editable files, so changes can be reviewed, versioned and applied through the normal PocketBase API and validation hooks.

A runtime is not a container image. The [runner](../runner) builds it once per pool into a read-only ZFS template, validates its libraries and smoke tests, and every cell mounts that template read-only. Releases pin an exact `runtime_versions` record.

> The hosted edition is branded **angelbase**, which is why environment variables and some generated paths use `ANGELBASE_`. The catalog itself is the same.

## Catalog

The catalog contains one base and the runtimes built on it. A base is not selectable by users; it is the shared FreeBSD 15.1 userland that child runtimes clone.

| Runtime | Display name | Kind | Version | Parent |
|---|---|---|---|---|
| `base-15-1-r9` | — | base | — | — |
| `bun` | Bun | runtime | 1.4.5 | `base-15-1-r9` |
| `go` | Go | runtime | 1.27.5 | `base-15-1-r9` |
| `mariadb` | MariaDB | application | 11.8.10 | `base-15-1-r9` |
| `node-24` | Node.js 24 | runtime | 24.22.3 | `base-15-1-r9` |
| `none` | None | runtime | — | `base-15-1-r9` |
| `php-8` | PHP | runtime | 8.5.13 | `base-15-1-r9` |
| `php-8-apache` | PHP (Apache) | runtime | 8.5.13 | `base-15-1-r9` |
| `pocketbase` | PocketBase | application | 0.42.3 | `base-15-1-r9` |
| `pocketid` | Pocket ID | application | 2.19.3 | `base-15-1-r9` |
| `postgresql` | PostgreSQL | application | 18.7 | `base-15-1-r9` |
| `python-3` | Python 3 | runtime | 3.14.10 | `base-15-1-r9` |
| `vaultwarden` | Vaultwarden | application | 1.37.5 | `base-15-1-r9` |
| `wordpress` | WordPress | application | 7.2 | `base-15-1-r9` |
| `workerd` | workerd | runtime | 1.20261202.1 | `base-15-1-r9` |

`none` is a minimal jail with no language runtime, for services that ship a statically linked binary. The `*-freebsd-build` repositories in the same workspace produce the FreeBSD binaries used by several catalog entries.

## Layout

Each runtime is a directory:

```text
catalog/node-24/
  runtime.json          complete configuration, file metadata, ordered references
  rootfs/               template files, when present
  setup/000.sh          setup commands, when present
  examples/source.txt   example source code, when present
  examples/build.sh     example build script, when present
  SKILL.md              optional agent instructions for the runtime
  icon.svg              original icon (PNG and WebP are also supported)
  README.md             runtime-specific notes, not imported
```

`runtime.json` stores parent and pool **names**, not database IDs. Runtime names match their directory names. Arrays retain database order; scripts and source files retain exact bytes, including trailing newlines. Environment values stay in JSON so multiline values and literal quotes round-trip correctly. File metadata controls installation order, modes and owners — host file permissions are not used. Only explicitly referenced assets are imported.

## Requirements

- Python 3.10+ (the tooling uses only the standard library).
- Network access to the target backend for `plan`, `apply` and `sync`.
- A PocketBase superuser token, or a superuser email and password.
- Runner pools and, for a child runtime, its parent must already exist on the target.

No credentials belong in this repository.

## Validate and test

```sh
python3 runtime.py validate catalog
python3 -m unittest discover -s tests -t . -v
```

`validate` checks the local manifest, references, file metadata, version pins and naming without network access. The unit tests cover parsing, hashing, version updates and schema handling.

To validate one runtime, point the command at its directory:

```sh
python3 runtime.py validate catalog/php-8-apache
```

## Plan and apply

`plan` is read-only and prints the records that would change, by name and field. It does not print environment values or script contents.

```sh
python3 runtime.py plan catalog
python3 runtime.py apply catalog --write
```

Applying writes through the existing PocketBase record API, so validation hooks, definition hashing and template queueing still run. Existing record IDs are preserved and remote runtimes absent locally are not deleted. Bases are created before children; parent and pool names are resolved on the target. Pools must already exist.

A configuration rollback is an earlier Git checkout followed by `plan` and `apply`. It does **not** roll back deployed services or restore historical `runtime_versions` records.

Apply is sequential, not transactional across the catalog: if a request fails, earlier writes remain. Rerun `plan` to see what is left. A changed definition queues a new template build; it never modifies an existing version or a running release. Reads retry `502`, `503` and `504` for about a minute, because a proxy in front of the backend can briefly fail while it restarts; writes never retry. If a gateway error outlasts the retries, the backend is down or the proxy is misconfigured.

`sync` applies in dependency order and waits for the resulting template builds:

```sh
python3 runtime.py sync catalog --write
```

The automatic update workflow uses `sync`. For a production change, apply the base first, wait for it to be ready, then apply the child runtime and deploy a new service release.

## Pull and rebase

`pull` exports the complete remote catalog into a **new** directory. Never overwrite the working catalog directly; compare first.

```sh
python3 runtime.py pull /tmp/runtime-refresh
diff -ru catalog /tmp/runtime-refresh
```

`rebase` updates `runtime.parent` for every non-base manifest, including disabled runtimes. It validates the target base and every child's pool membership before writing, skips already-current runtimes, and edits local files only. Review the diff, then use `plan`/`apply` to sync.

```sh
python3 runtime.py rebase catalog base-15-1-r9 --dry-run
python3 runtime.py rebase catalog base-15-1-r9
```

Base manifests and referenced assets are not changed by `rebase`.

## Credentials

| Method | Use |
|---|---|
| `ANGELBASE_TOKEN` | CI and automation; a PocketBase superuser token |
| `--email` + a hidden password prompt | Interactive local use |
| `--password-file /private/path` | A local password file, mode 0600; never committed |

```sh
ANGELBASE_TOKEN=... python3 runtime.py plan catalog --url https://console.example.com
python3 runtime.py apply catalog --write --email admin@example.com
```

`--url` selects another backend; it must be HTTPS, or HTTP on localhost. The tool never writes credentials into the catalog, and plans omit secret values.

## Adding or changing a runtime

1. Copy a similar directory under `catalog/` and set `runtime.name` to the directory name.
2. Set `runtime.parent` to an enabled base (or a suitable child), and list the pools that should build it.
3. Put packages in `runtime.packages`; put fetched files, symlinks and build-time setup in `runtime.setup_commands` or `rootfs/`, with each file registered in the manifest.
4. Put fixed variables in `runtime.envs`; put variables the service must supply in `runtime.required_envs`.
5. Fill the presentation fields (`display_name`, `description`, `icon`, examples) — they are not part of the definition hash.
6. Add smoke tests with absolute paths; their `PATH` may not include `/usr/local/bin`.
7. Add a runtime-specific `README.md` for operator notes. Only referenced assets are imported.
8. Validate, test, plan, then apply.

Parent and pools must exist on the target. Use `base_packages` only for a base or a runtime without a parent. See [`CLAUDE.md`](CLAUDE.md) for the contributor conventions and [`RPC.md`](RPC.md) before adding actions.

## Automatic updates

[`Update runtimes`](.github/workflows/runtime-updates.yml) runs daily, queues
weekly template rebuilds, and can be dispatched manually on the default branch.
It:

1. Queries FreeBSD package versions with the upstream `pkg` client, cached between runs.
2. Updates pins, validates the catalog and runs the unit tests.
3. Commits changed manifests.
4. Runs `sync` against the configured backend, even when Git has no changes, so an interrupted sync can finish and catalog builds are awaited.
5. On the weekly schedule, after the catalog is applied, sets the hidden
   `rebuild` switch on every runtime named in
   [`weekly-rebuilds.json`](weekly-rebuilds.json). The switch queues a fresh
   template build without changing the runtime definition.

Add a runtime name to `weekly-rebuilds.json` to include it. The name must match
an enabled catalog runtime; the script fails before writing anything when a name
is unknown or disabled. Run `python3 rebuild_runtimes.py --dry-run` to check the
list, or without `--dry-run` to queue the rebuilds now.

Configuration:

| Name | Kind | Value |
|---|---|---|
| `ANGELBASE_URL` | repository variable | Backend origin |
| `FREEBSD_PORTS_BRANCH` | repository variable | `latest` or `quarterly`, matching the runners |
| `ANGELBASE_TOKEN` | repository secret | PocketBase superuser token |

The workflow needs permission to push commits to the default branch. Deploy the backend migration for `runtimes.version` before enabling it. Package discovery runs on Ubuntu; the FreeBSD runners install the packages during template builds. The client verifies the FreeBSD repository signature and respects pkg version ordering, epochs and revisions.

`runtime.version` stores the primary version as dotted numbers. Setup scripts add upstream tag prefixes when constructing URLs; package pins keep full FreeBSD revisions and epochs. A top-level `sha256` pins downloaded archives. The sync tool exports `VERSION` and `VERSION_SHA256` to setup scripts.

Base revisions and child rebases are managed manually. Sync waits for ready builds in the configured pools. Stay Current can roll eligible services forward as soon as a template is ready. A failed build for an already-applied definition requires operator intervention.

## RPC and service operations

The active base pins Lua 5.4, POSIX bindings and the shared RPC library. PocketBase, Pocket ID, PostgreSQL and MariaDB declare `runtime.rpc`; other applications can opt in. An empty `rpc` means no management operations.

Read [`RPC.md`](RPC.md) before adding an adapter, and [`service-operations.md`](../docs/service-operations.md) for the full backend/frontend contract. Key rules:

- Keep the four CLI verbs `describe`, `inspect`, `read` and `invoke`, protocol 1. Requests arrive on stdin; IDs are JSON object keys.
- Run as UID 1000. Use absolute executables and literal argv; never interpolate input into shell source.
- Expose readiness separately from listener readiness. Initial account setup happens through actions, not required environment variables.
- Message operations (`type: "message"`) are instruction cards with an optional service-relative link; Continue only acknowledges the instructions.
- Table actions reference operation keys and bind immutable input fields to columns; resolve targets by opaque row ID and recheck identity before mutation.

The rollout order is: backend migration → rebuilt runner → frontend → base runtime → child runtime → redeploy services. Applying files alone does not update existing cells.

## Application notes

### PostgreSQL

PostgreSQL's initial administrator is configured through its post-install action, not a required credential variable. Its entrypoint waits without a listener until initialization completes, then enables TCP and `/tmp/postgres` sockets. Actions expose database users and databases: create/change/delete users, optionally create a matching database, and create/delete databases with dependency checks. The `postgres` administrator is protected and uses Set admin password. See [`catalog/postgresql/README.md`](catalog/postgresql/README.md).

### MariaDB

MariaDB provides a reusable root-password action, a private Unix socket and no required credential variable. Actions expose Database users and Databases with the same matching-database option. Accounts use the `%` host wildcard; grants apply only to the requested literal database. See [`catalog/mariadb/README.md`](catalog/mariadb/README.md) and its opt-in MariaDB 11.8 integration test.

### PocketBase

PocketBase is a child of the base with no extra packages: its binary is static. The `angelbase-pocketbase` entrypoint runs as UID 1000, creates `/srv/data/pb_data`, `/srv/data/pb_hooks` and `/srv/data/pb_public`, and serves on `0.0.0.0:$PORT`. Attach a volume at `/srv/data` for persistence. See [`pocketbase-freebsd-build`](../pocketbase-freebsd-build) for the binary and [`catalog/pocketbase/README.md`](catalog/pocketbase/README.md) for the setup action.

### Vaultwarden

Vaultwarden uses the FreeBSD build from [`vaultwarden-freebsd-build`](../vaultwarden-freebsd-build) and the matching web vault. The entrypoint sets `ROCKET_ADDRESS=0.0.0.0` and `ROCKET_PORT` from `PORT`; `DATA_FOLDER` is `/srv/data`, `WEB_VAULT_FOLDER` is `/usr/local/share/web-vault`, and `DATABASE_URL` defaults to SQLite with optional PostgreSQL. Attach a volume at `/srv/data`. See [`catalog/vaultwarden/README.md`](catalog/vaultwarden/README.md).

### WordPress

WordPress runs lighttpd and PHP-FPM with a pinned read-only core, a persistent `wp-content` volume, WP-CLI and Lua actions. MariaDB stays in a separate private service; the user supplies database credentials. A shared service selector chooses the MariaDB private endpoint with namespace, network and runtime checks. See [`catalog/wordpress/README.md`](catalog/wordpress/README.md).

### Pocket ID

Pocket ID exposes a message operation with an **Open Pocket ID setup** link to the service's `/setup` path. The frontend resolves the current public HTTPS address; the runtime never supplies a hostname. Deploy the message-capable backend, rebuilt runner and frontend before applying `catalog/pocketid`. See [`RPC.md`](RPC.md#message-operations-and-application-setup-links).

### workerd

The `workerd` runtime uses the FreeBSD build from [`workerd-freebsd-build`](../workerd-freebsd-build). It supports Cloudflare Workers-style bindings through the `wrangler.jsonc` configuration; see the example service in [`workerd-example-service`](../workerd-example-service).

## Tests

```sh
python3 -m unittest discover -s tests -t . -v
```

Focused suites:

```sh
python3 -m unittest -v tests.test_lua_rpc
python3 -m unittest -v tests.test_lua_rpc_tables
python3 -m unittest -v tests.test_postgresql_rpc tests.test_mariadb_rpc
python3 -m unittest -v tests.test_service_field
```

Native integration tests need the real application:

```sh
# PostgreSQL 18
docker build -t angelbase-postgres-tables-test:18 tests/postgresql-tables
ANGELBASE_POSTGRES_TABLES_IMAGE=angelbase-postgres-tables-test:18 \
  python3 -m unittest -v tests.test_postgresql_tables

# MariaDB 11.8
docker build -t angelbase-mariadb-tables-test:11.8 tests/mariadb-tables
ANGELBASE_MARIADB_TABLES_IMAGE=angelbase-mariadb-tables-test:11.8 \
  python3 -m unittest -v tests.test_mariadb_tables
```

The PocketBase integration test uses the installed CLI with temporary data and a local server; it skips when the CLI is unavailable. WordPress has its own native PHP 8.5/FPM, lighttpd and MariaDB checks in [`catalog/wordpress/README.md`](catalog/wordpress/README.md). A passing Linux/container test does not validate FreeBSD jail devices, peer authentication or permissions; verify on a real runner.

## Operational boundary

`runtime_versions`, definition hashes, build status, snapshots, record IDs and timestamps are operational state in PocketBase, not in this repository. The catalog is configuration. See [`runtime-versioning.md`](../docs/runtime-versioning.md) for the boundary and verification rules.

The tool checks the server schema and refuses unrecognized fields rather than silently dropping configuration. Optional fields such as `compiled_default`, `target_binary_example` and `target_binary_example_editor` are supported when the target exposes them; `audit_policy` may be absent. A manifest must match its target schema.

## Related repositories

| Repository | Role |
|---|---|
| `backend` | `runtimes` and `runtime_versions` collections, validation hooks, build queue |
| `runner` | Builds templates, runs cells, retires versions |
| `frontend` | Runtime cards, service creation, Actions UI |
| `user-docs` | End-user runtime documentation |
| `docs` | [`runtime-versioning.md`](../docs/runtime-versioning.md), [`service-operations.md`](../docs/service-operations.md) |
| `pocketbase-freebsd-build`, `vaultwarden-freebsd-build`, `workerd-freebsd-build`, `wkhtmltopdf-freebsd-build` | FreeBSD binaries used by catalog entries |

## License

BSD-3-Clause. See [LICENSE](LICENSE).

The catalog tooling and manifests are covered by this repository's BSD-3-Clause license, except where a file or asset states otherwise. Runtime contents include third-party software under its own licenses; each runtime's README and the upstream packages carry those terms.
