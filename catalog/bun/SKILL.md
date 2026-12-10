---
name: use-runtime-bun
description: Bun (JavaScript, TypeScript).
---

# Bun

Runs JavaScript and TypeScript directly with Bun, which also installs packages and bundles. Pick it for Bun projects (`bun.lock`, `Bun.serve`). For Node.js projects, use `node-24`; Node.js isn't available here.

## Prepare the project

- Listen on `0.0.0.0` and the port in the `PORT` variable. Always pass `hostname: "0.0.0.0"` to `Bun.serve`.
- Commit `bun.lock` so builds are reproducible. The service redeploys on its own when the runtime is upgraded (Stay Current is on by default).
- Install packages in the build, never at start: the project directory is read-only while the service runs.
- Bun skips dependency lifecycle scripts (`postinstall` and similar) unless the package is listed in `trustedDependencies` in `package.json`. Add a package there when it needs its script.
- There is no C compiler, so native addons that compile on install don't build. Prefer pure JavaScript packages.
- The app can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced. Keep databases and uploads on a volume.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "bun"]
```

From a repository, pass the build yourself. When `--start` is omitted, the start command is `bun src/index.ts`; pass `--start` if the entry point is elsewhere.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "bun", "--tier", "<tier>", "--repo", "<url>", "--build", "bun install"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

To bundle first, build with `bun install && bun build ./src/index.ts --outdir dist --target bun` and start with `--start "bun dist/index.js"`. Always give `bun build` an entry point.

For a single file in the Code editor, the start command `bun index.ts` is filled in. The editor can't install packages, so use only Bun's built-in APIs. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "bun", "--tier", "<tier>", "--source-filename", "index.ts", "--source-code", "<code>"]
```

A background process with no HTTP server is a worker: add `"--type", "worker"` and keep it in the foreground.

## Everyday tasks

- Set variables: `["env", "set", "web", "DATABASE_URL=...", "--secret", "DATABASE_URL"]`. The service redeploys with them.
- Keep an embedded database such as SQLite on a volume, and open it at `/srv/data/app.db`:

```json
["--namespace", "<slug>", "volume", "create", "web-data", "--service", "web", "--mount", "data", "--size", "1024"]
```

- Read logs with `service logs web` and build output with `release log web`.

## Troubleshooting

- Service never becomes healthy: the server binds `localhost` or a fixed port. Pass `hostname: "0.0.0.0"` and `port: Number(process.env.PORT)`.
- `Cannot find package` at start: the build didn't install it. Pass `--build "bun install"` with `service update`, then deploy again.
- A package fails at run time after a clean install: its install script was skipped. Add it to `trustedDependencies` and redeploy.
- Build fails compiling native code: there is no C compiler. Replace the package with a pure JavaScript one.
- Writes fail with a read-only error: write to a volume path or `/tmp`.
