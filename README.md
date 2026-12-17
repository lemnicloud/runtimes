# angelbase runtimes

[![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)](LICENSE)
[![Update runtimes](https://github.com/lemnicloud/runtimes/actions/workflows/runtime-updates.yml/badge.svg)](https://github.com/lemnicloud/runtimes/actions/workflows/runtime-updates.yml)

The runtime catalog for [angelbase](https://angelbase.ai.id), a PaaS that runs every service in its own FreeBSD jail.

A **runtime** is the userland a service runs on: a FreeBSD base plus a language toolchain, or a ready-to-run application such as PostgreSQL. The control plane stores runtimes as records in its `runtimes` collection. This repository holds those records as editable files, so changes are reviewed and versioned in Git and applied through the normal API, where the backend's validation hooks still run.

A runtime is not a container image. A runner builds each runtime once per pool into a read-only ZFS template, checks its libraries and smoke tests, and every cell (a running instance of a service) mounts that template read-only. Each release of a service pins one exact build of its runtime.

User documentation for deploying on angelbase is at <https://angelbase.ai.id/docs/>.

## How this fits into angelbase

| Repository | Role |
|---|---|
| [backend](https://github.com/lemnicloud/backend) | Control plane: the `runtimes` and `runtime_versions` collections, validation hooks, build queue, service operations API |
| [runner](https://github.com/lemnicloud/runner) | Per-host agent: builds runtime templates, runs cells in jails, executes runtime RPC |
| [frontend](https://github.com/lemnicloud/frontend) | Console: runtime cards, service creation, the Actions UI |
| [cli](https://github.com/lemnicloud/cli) | `abcli`, the command-line client |
| [user-docs](https://github.com/lemnicloud/user-docs) | End-user documentation, including runtime guides |
| [kproxy](https://github.com/lemnicloud/kproxy), [kproxy-logs-ingest](https://github.com/lemnicloud/kproxy-logs-ingest) | Edge proxy and its access-log collector |
| [pocketbase-freebsd-build](https://github.com/lemnicloud/pocketbase-freebsd-build), [vaultwarden-freebsd-build](https://github.com/lemnicloud/vaultwarden-freebsd-build), [workerd-freebsd-build](https://github.com/lemnicloud/workerd-freebsd-build), [wkhtmltopdf-freebsd-build](https://github.com/lemnicloud/wkhtmltopdf-freebsd-build) | FreeBSD binaries used by catalog entries |
| [workerd-example-service](https://github.com/lemnicloud/workerd-example-service) | Example service for the `workerd` runtime |

## Runtimes

Every runtime is a child of the single base, `base-15-1-r9`, the shared FreeBSD 15.1 userland. A base is not selectable by users. An **application** runs ready-made software with its data on a volume and no source repository; the other runtimes build and run your code.

| Name | Display name | Application | Description |
|---|---|---|---|
| `bun` | Bun | no | All-in-one toolkit for JavaScript and TypeScript apps. |
| `go` | Go | no | An open source programming language for building secure, scalable systems. |
| `mariadb` | MariaDB | yes | A general purpose open source relational database. |
| `node-24` | Node.js 24 | no | Cross-platform JavaScript runtime for servers, web apps and command-line tools. |
| `none` | None | no | Minimal FreeBSD environment without a language runtime, for statically linked binaries. |
| `odoo-20` | Odoo 20 | no | Odoo 20 Community business apps; custom addons come from the service's repository. |
| `php-8` | PHP | no | PHP with lighttpd and PHP-FPM. |
| `php-8-apache` | PHP (Apache) | no | PHP with Apache, for `.htaccess` configuration. |
| `pocketbase` | PocketBase | yes | Open source backend in one file. |
| `pocketid` | Pocket ID | yes | OpenID Connect and OAuth 2.0 provider that signs users in with passkeys. |
| `postgresql` | PostgreSQL | yes | Open source object-relational database. |
| `python-3` | Python 3 | no | Python 3 programming language. |
| `vaultwarden` | Vaultwarden | yes | Bitwarden-compatible server written in Rust. |
| `wordpress` | WordPress | yes | WordPress on lighttpd and PHP-FPM, with a separate MariaDB service. |
| `workerd` | workerd | no | Cloudflare Workers-compatible JavaScript runtime. |

Current versions are pinned in each `runtime.json` (`runtime.version`) and updated automatically; see [Automatic updates](#automatic-updates). Each runtime directory has a `README.md` with operator notes, for example [PostgreSQL](catalog/postgresql/README.md), [MariaDB](catalog/mariadb/README.md), [WordPress](catalog/wordpress/README.md) and [Odoo](catalog/odoo-20/README.md).

## Repository layout

```text
catalog/<runtime>/        one directory per runtime (see below)
templates/<name>/         service templates: several connected services (see below)
runtime.py                validate, plan, apply, sync, pull and rebase the catalog
update_versions.py        resolve current upstream and FreeBSD package pins
templates.py              validate, plan and apply the service templates
rebuild_runtimes.py       queue fresh template builds for runtimes in weekly-rebuilds.json
check_freebsd_ports.sh    query FreeBSD package versions with a native pkg client
build_freebsd_pkg.sh      build that pkg client on Linux for the workflow
tests/                    unit tests and opt-in integration test images
RPC.md                    the runtime RPC protocol and jail constraints
CLAUDE.md                 conventions for authoring runtimes
```

### A runtime directory

```text
catalog/workerd/
  runtime.json          complete configuration, file metadata, ordered references
  rootfs/               files installed into the template, when present
  setup/000.sh          build-time setup commands, when present
  examples/source.txt   example source code, when present
  examples/build.sh     example build script, when present
  SKILL.md              instructions for AI agents working with the runtime, when present
  icon.svg              icon (PNG and WebP are also supported)
  README.md             operator notes; not imported
```

`runtime.json` stores parent and pool **names**, not database IDs, and a runtime's name matches its directory name. Arrays keep database order, and scripts and source files keep their exact bytes, including trailing newlines. Environment values stay in JSON so multiline values and literal quotes round-trip. The `files` array registers each rootfs file's source, target path, mode and owner; host file permissions are not used. Setup order comes from `setup_commands`, not filenames. Only files the manifest references are imported.

Two separate stages use these files:

- **Build time.** Packages listed in `runtime.packages` are installed and `setup/` scripts run as root in a chroot of the template, with network access. A failing script fails the build.
- **Run time.** The entrypoint runs in the cell as UID 1000, with a read-only jail root and release tree. Only the attached volume, `/tmp` and `/var/tmp` are writable.

[CLAUDE.md](CLAUDE.md) describes these constraints in detail.

## Requirements

- Python 3.10 or later. The tooling uses only the standard library.
- For the full unit test suite: `lua`, `openssl` and `php` on `PATH`. Tests whose tools are missing are skipped.
- For `plan`, `apply`, `sync` and `pull`: network access to the target backend and a superuser login (see [Credentials](#credentials)).

## Validate and test

Run these from the repository root:

```sh
python3 runtime.py validate catalog
python3 -m unittest discover -s tests -t .
```

`validate` checks manifests, file references, file metadata, version pins and naming without network access. Point it at one directory to validate a single runtime, for example `python3 runtime.py validate catalog/php-8-apache`.

The unit tests cover manifest parsing and hashing, version updates, schema handling and the RPC adapters. To run one module:

```sh
python3 -m unittest -v tests.test_lua_rpc_tables
```

Some integration tests need the real application and are opt-in. Build the image from `tests/`, then point the test at it:

```sh
docker build -t angelbase-postgres-tables-test:18 tests/postgresql-tables
ANGELBASE_POSTGRES_TABLES_IMAGE=angelbase-postgres-tables-test:18 \
  python3 -m unittest -v tests.test_postgresql_tables

docker build -t angelbase-mariadb-tables-test:11.8 tests/mariadb-tables
ANGELBASE_MARIADB_TABLES_IMAGE=angelbase-mariadb-tables-test:11.8 \
  python3 -m unittest -v tests.test_mariadb_tables
```

The MariaDB and WordPress runtime READMEs list their own integration checks. The PocketBase test uses the installed `pocketbase` CLI with temporary data and skips when it is missing. A passing Linux or container test does not validate FreeBSD jail devices, peer authentication or permissions; verify on a real runner.

## Plan, apply and sync

These commands are for operators of an angelbase installation. `plan` is read-only and prints the records that would change, by name and field, without environment values or script contents:

```sh
python3 runtime.py plan catalog
python3 runtime.py apply catalog --write
python3 runtime.py sync catalog --write
```

`apply` writes through the backend's record API, so validation hooks, definition hashing and template build queueing still run. Record IDs are preserved, and remote runtimes absent locally are not deleted. Bases are created before children, and parent and pool names are resolved on the target. The parent and the pools must already exist there; the pool names in this catalog are those of the hosted platform.

`apply` is sequential, not transactional: if a request fails, earlier writes remain, and a new `plan` shows what is left. A changed definition queues a new template build; it never modifies an existing build or a running release. Reads retry `502`, `503` and `504` for about a minute; writes never retry.

`sync` applies in dependency order and then waits for the resulting template builds. A configuration rollback is an earlier Git checkout followed by `plan` and `apply`; it does not roll back deployed services.

### Pull and rebase

`pull` exports the complete remote catalog into a new directory. Compare it with the working catalog rather than overwriting it:

```sh
python3 runtime.py pull /tmp/runtime-refresh
diff -ru catalog /tmp/runtime-refresh
```

`rebase` moves every non-base runtime to another base, editing local files only. It checks the target base and each child's pools first and skips runtimes that are already current:

```sh
python3 runtime.py rebase catalog base-15-1-r9 --dry-run
```

### Credentials

| Setting | Use |
|---|---|
| `ANGELBASE_URL` or `--url` | Backend origin. HTTPS, or HTTP on localhost. Defaults to `https://angelbase.ai.id`. |
| `ANGELBASE_TOKEN` | A superuser token. When set, it is used instead of an email and password. |
| `ANGELBASE_EMAIL` or `--email` | Superuser email, when no token is set. |
| `ANGELBASE_PASSWORD_FILE` or `--password-file` | File holding the superuser password (mode 0600, outside the repository). Without it, the tools prompt. |

```sh
ANGELBASE_TOKEN=... python3 runtime.py plan catalog --url https://console.example.com
ANGELBASE_EMAIL=admin@example.com python3 runtime.py apply catalog --write
```

The tools never write credentials into the catalog. Never commit credentials to this repository.

## Service templates

A **service template** creates several connected services from the console in one go, such as WordPress with its MariaDB database. It is not a runtime's built ZFS template. Each one is `templates/<name>/template.json`: the questions to ask, the services to create, and the runtime operations that connect them. A template holds data only, never scripts.

```sh
python3 templates.py validate
python3 templates.py plan
python3 templates.py apply --write
```

`validate` is offline. It checks every step against the RPC descriptors in `catalog/`, so renaming an operation or field that a template uses fails here first. The backend checks the rest of the definition when it is saved. `plan` and `apply` take the same credentials as `runtime.py`.

`apply` writes definitions only. A new template arrives switched off: try it on a development backend first, then set `enabled` on its record in the backend's `service_templates` collection. `enabled` and `sort_order` belong to the operator and are never overwritten; a definition edited in the backend is. A template removed here stays in the backend until an operator disables or deletes it.

To add one, copy `templates/wordpress` and set `name` to the new directory name. Every action that uses a generated password must be safe to repeat, or declare `if_exists`, because setup can be interrupted and continued.

## Automatic updates

The [Update runtimes](.github/workflows/runtime-updates.yml) workflow runs daily and can be started manually on the default branch. It:

1. Builds a native FreeBSD `pkg` client on Ubuntu (cached between runs) and queries current package versions. The client verifies the FreeBSD repository signature.
2. Runs `update_versions.py` to update pins: FreeBSD package versions, and upstream releases with their SHA-256 digests for runtimes that download a binary.
3. Validates the catalog and the service templates, and runs the unit tests.
4. Commits changed manifests as "Update runtime versions".
5. Runs `sync` against the configured backend, even when nothing changed, so an interrupted sync finishes.
6. Applies the service templates, even when a runtime build failed in step 5.
7. On the weekly Monday run, queues a fresh template build for every runtime named in [`weekly-rebuilds.json`](weekly-rebuilds.json), without changing its definition. Check that list with `python3 rebuild_runtimes.py --dry-run`.

Changes merged to the default branch are applied to the hosted platform by the next run. The workflow uses these settings:

| Name | Kind | Value |
|---|---|---|
| `ANGELBASE_URL` | repository variable | Backend origin |
| `FREEBSD_PORTS_BRANCH` | repository variable | `latest` or `quarterly`, matching the runners |
| `ANGELBASE_TOKEN` | repository secret | Superuser token |

`runtime.version` holds the primary version as dotted numbers. Setup scripts add upstream tag prefixes when they build URLs, package pins keep full FreeBSD revisions and epochs, and a top-level `sha256` pins downloaded archives. Setup scripts receive the pins as `VERSION` and `VERSION_SHA256`. Base revisions and rebases are managed by hand.

## Adding or changing a runtime

1. Copy a similar directory under `catalog/` and set `runtime.name` to the new directory name.
2. Set `runtime.parent` to the enabled base and list the pools that should build it.
3. Put FreeBSD packages in `runtime.packages`. Put fetched files, symlinks and other build steps in `setup/` scripts or `rootfs/` files, and register each one in the manifest.
4. Put fixed variables in `runtime.envs` and variables the service must supply in `runtime.required_envs`.
5. Fill in the presentation fields (`display_name`, `description`, icon, examples). They are not part of the definition hash.
6. Add smoke tests with absolute paths; their `PATH` may not include `/usr/local/bin`.
7. Add a `README.md` with operator notes, and a `SKILL.md` if agents need runtime-specific guidance.
8. Run `validate` and the tests.

[CLAUDE.md](CLAUDE.md) has the full conventions, including entrypoint scripts and what a cell can write.

## Runtime RPC

A runtime can expose management operations (for example creating database users or setting an administrator password) in the console's Actions page. It does so with an RPC adapter: a Lua script named in `runtime.rpc` that answers the `describe`, `inspect`, `read` and `invoke` verbs as UID 1000 inside the jail, using the shared SDK in the base. MariaDB, Odoo, PocketBase, Pocket ID, PostgreSQL and WordPress declare adapters; an empty `rpc` means no operations. Initial account setup happens through these actions, not through required environment variables.

[RPC.md](RPC.md) specifies the protocol, descriptors, forms, tables and the jail constraints an adapter must handle.

## What is not in this repository

Build records (`runtime_versions`), definition hashes, build status, snapshots, record IDs and timestamps are operational state in the backend. The catalog is configuration only. The tool checks the target's schema and refuses fields it does not recognize instead of dropping them.

## Contributing

Issues and pull requests are welcome. Before opening a pull request, run `python3 runtime.py validate catalog` and the unit tests, and follow [CLAUDE.md](CLAUDE.md). Keep each change focused on one runtime or one tool where possible. Note in the pull request anything you could only test on Linux, since FreeBSD jail behavior can differ.

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md). Do not open public issues for them.

## License

BSD-3-Clause; see [LICENSE](LICENSE). Runtimes install third-party software under its own licenses.
