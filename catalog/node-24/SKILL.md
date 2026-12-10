---
name: use-runtime-node-24
description: Node.js 24.
---

# Node.js 24

Runs JavaScript and TypeScript apps on Node.js 24 with npm or yarn. Pick it for Node.js servers such as Express or Fastify. pnpm isn't available.

## Prepare the project

- Listen on `0.0.0.0` and the port in the `PORT` variable: `app.listen(Number(process.env.PORT), "0.0.0.0")`. For Next.js, start with `next start -H 0.0.0.0 -p $PORT`.
- Commit the lockfile (`package-lock.json` or `yarn.lock`). The service redeploys on its own when the runtime is upgraded (Stay Current is on by default), so builds must be reproducible.
- Install packages and compile TypeScript or bundles in the build, never at start: the project directory is read-only while the service runs.
- There is no C compiler, so native addons don't build, and prebuilt Linux binaries don't load. Prefer pure JavaScript packages.
- npm skips dependency install scripts unless they are approved, so packages such as `esbuild`, `sharp`, and `prisma` don't run their `postinstall`. When a package needs a setup step, run it in the build yourself, for example `npx prisma generate`.
- The app can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced. Keep uploads and databases on a volume.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "node-24"]
```

From a repository, pass the build yourself. When `--start` is omitted, the start command is `node src/index.js`; pass `--start` for any other entry point.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "node-24", "--tier", "<tier>", "--repo", "<url>", "--build", "npm install"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

For TypeScript or a framework with a build step, include dev dependencies and start the output:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "node-24", "--tier", "<tier>", "--repo", "<url>", "--build", "npm ci --include=dev && npm run build", "--start", "node dist/index.js"]
```

For a single file in the Code editor, the start command `node index.js` is filled in. The editor can't install packages, so use only Node.js built-in modules. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "node-24", "--tier", "<tier>", "--source-filename", "index.js", "--source-code", "<code>"]
```

A background process with no HTTP server is a worker: add `"--type", "worker"` and keep it in the foreground.

## Everyday tasks

- Set variables: `["env", "set", "web", "NODE_ENV=production", "DATABASE_URL=...", "--secret", "DATABASE_URL"]`. The service redeploys with them. `NODE_ENV` also reaches the build; see Troubleshooting.
- Keep uploads or an embedded database on a volume, at the absolute path `/srv/data`:

```json
["--namespace", "<slug>", "volume", "create", "web-data", "--service", "web", "--mount", "data", "--size", "1024"]
```

- Read logs with `service logs web` and build output with `release log web`.

## Troubleshooting

- `tsc: not found` or `vite: not found` in the build: `NODE_ENV=production` makes npm skip dev dependencies. Build with `npm ci --include=dev && npm run build`.
- `Cannot find module` at start: the build didn't install it, or `--start` points at source that wasn't compiled. Check `release log web`, fix `--build` or `--start` with `service update`, and redeploy.
- A package fails at run time with a missing binary or generated client: its install script was skipped. Run its setup command in the build, or replace it.
- Build fails compiling native code (`node-gyp`): there is no C compiler. Use a pure JavaScript package.
- Service never becomes healthy: the server listens on `localhost` or a fixed port. Listen on `0.0.0.0` and `PORT`.
- Writes fail with a read-only error: write to a volume path or `/tmp`.
