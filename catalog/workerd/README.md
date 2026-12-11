# workerd

`setup/000.sh` downloads the pinned FreeBSD amd64 build from the companion [`workerd-freebsd-build`](https://github.com/lemnicloud/workerd-freebsd-build) repository (release `v<version>`), verifies the manifest's SHA-256 digest, installs `/usr/local/bin/workerd`, and records its version and compatibility date in `/usr/local/libexec/angelbase-workerd/workerd.json` for the npm shim.

Packages: `node24` and `npm-node24` (builds, and the start script's config filter), `esbuild` (the native binary, for projects without their own).

## Start

workerd reads `wrangler.json` and `wrangler.jsonc` itself (not `wrangler.toml`), bundles `main` with esbuild at every start, and serves it. Two things stop `workerd serve .` from working on `/srv` as is:

- It rejects top-level fields it doesn't know, and new projects carry deploy-only ones such as `observability` and `upload_source_maps`.
- It writes the bundle to `.wrangler/tmp` next to the config, and `/srv` is read-only.

So `angelbase-workerd`:

1. runs `wrangler-config.mjs`, which copies the accepted fields of the project's config to `/tmp/angelbase-workerd/wrangler.json`, warns about the dropped ones, and makes `main` and `assets.directory` absolute. It refuses Python Workers (`main` ending in `.py`, or the `python_workers` compatibility flag), which would make workerd download Pyodide at start. Without `wrangler.json`, `wrangler.jsonc` or `wrangler.toml`, a directory with exactly one `.js`, `.mjs`, `.ts` or `.mts` file (a code editor service) gets a generated config instead: `name` from `ANGEL_SERVICE_NAME` (else `worker`), that file as `main`, workerd's compatibility date from `workerd.json`;
2. sets `WORKERD_ESBUILD` to `node_modules/.bin/esbuild` when the project has it (wrangler projects do), else `/usr/local/bin/esbuild`, since workerd looks for `node_modules` next to the config;
3. `exec`s `workerd serve --experimental --data-dir <state> --socket-addr "http=*:$PORT" /tmp/angelbase-workerd/wrangler.json` (8787 without `PORT`).

State (Durable Objects, KV, D1, R2, Queues, Workflows, caches) goes to `/srv/.wrangler/state/workerd` when a volume is mounted at `.wrangler` (`required_mount_path`, so always `/srv/.wrangler`, whatever `root_dir` is); otherwise to `/tmp/angelbase-workerd/state`, lost when the cell stops.

Accepted top-level fields, from `struct Wrangler` in workerd's `src/workerd/server/cli/wrangler.rs`: `$schema`, `name`, `main`, `compatibility_date`, `compatibility_flags`, `vars`, `durable_objects`, `exports`, `migrations`, `kv_namespaces`, `r2_buckets`, `triggers`, `queues`, `workflows`, `d1_databases`, `secrets_store_secrets`, `ratelimits`, `no_bundle`, `assets`. Update `ACCEPTED` in `wrangler-config.mjs` when a workerd release changes them.

## npm `workerd` package

The npm `workerd` package (a dependency of `miniflare` and `wrangler`) has no FreeBSD binary: `lib/main.js` and its `install.js` postinstall throw "Unsupported platform", so `require("workerd")` and `npx wrangler` fail. `PATH` starts with `/usr/local/workerd/bin`, whose `node` wrapper adds `--require=/usr/local/libexec/angelbase-workerd/npm-hooks.cjs` to `NODE_OPTIONS` (keeping a tier's) and runs `/usr/local/bin/node`. `npm` and `npx` run through it (`#!/usr/bin/env node`). `npm-hooks.cjs` uses `module.registerHooks` to replace three files of that package, wherever it is installed:

| File | Replacement |
|---|---|
| `install.js` | empty |
| `lib/main.js` | exports `/usr/local/bin/workerd`, its version and compatibility date |
| `bin/workerd` | runs `/usr/local/bin/workerd` |

npm 12 blocks dependency install scripts unless approved, so `npm install` warns that `workerd` and `esbuild` scripts were blocked; that is expected. A wrangler project's own esbuild works without its postinstall.

## Proxy headers

The workerd build (patch `0005` in [`workerd-freebsd-build`](https://github.com/lemnicloud/workerd-freebsd-build)) makes `workerd serve` on a wrangler config take the request's scheme from `X-Forwarded-Proto`, so `request.url` is `https://` behind kproxy's TLS. `client_ip_header` `CF-Connecting-IP` in `runtime.json` has kproxy set that header to the client address on every request to these services, overwriting the client's own.

## Environment

| Variable | Value |
|---|---|
| `PATH` | `/usr/local/workerd/bin:/usr/local/bin:/usr/bin:/bin` |

## Tested

FreeBSD 15.1 amd64, outside a jail, as an unprivileged user with a read-only project directory: the setup script; `npm install` and `npx wrangler --version` (wrangler 4.171.0) through the shim, and their failure without it; a `create-cloudflare` TypeScript Hono project with assets, unchanged; the editor starter and a single `.ts` file without a config, and two scripts refused; dropped `observability` and `upload_source_maps`; KV state kept across restarts on a writable `.wrangler`.
