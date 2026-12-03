---
name: use-runtime-bun
description: Runtime guide for Bun services: Bun 1.4.5 build and start commands, port binding, TypeScript handling, bundling, and pitfalls. Load when creating, configuring, deploying, or debugging a service on the bun runtime.
---

# Bun runtime

## What it is
- Code runtime (not an application) based on `base-15-1-r7`. Bun 1.4.5 at `/usr/local/bin/bun`; `bunx` is a symlink to it. Runs as user `bun`, shell `/usr/local/bin/angelcloud-shell`.
- Minimum 0.5 CPU and 512 MB memory. On-demand eligible (public web services only). Not private, no volume required, no environment preset.
- Bun runs TypeScript and JavaScript directly, and includes the package manager and bundler. There is no Node.js here (use `node-24` for that).
- `compiled_default` is false: the whole source tree ships to the running service.

## Build and start
| Setting | Repository service | Code editor service |
| --- | --- | --- |
| Start command (`entrypoint`) | `bun src/index.ts` (example) | `bun index.ts` |
| Source file | your repo | `index.ts` |
| Build script | `bun install` is often the whole build | empty |

Optional bundle step (the `build_script` example):
```sh
bun install
bun build ./src/index.ts --outdir dist --target bun
```
Then start with `bun dist/index.js`. `bun build` with no entrypoint argument fails, so never leave it bare.

## Port and binding
Default service port is 3000. Read `PORT` and bind `0.0.0.0`. The starter:
```ts
const server = Bun.serve({
  hostname: "0.0.0.0",
  port: Number(process.env.PORT ?? 3000),
  fetch(req: Request): Response {
    const { pathname } = new URL(req.url);
    if (pathname === "/") return new Response("Hello from angelbase");
    return Response.json({ error: "Not Found" }, { status: 404 });
  },
});
```

## Pitfalls
- Do not rely on installing packages at start: `/srv` is read-only, so `node_modules` must come from the build (`bun install`). Dependencies are cached in the build cache automatically.
- Always pass `hostname: "0.0.0.0"` to `Bun.serve`.
- Write files only to a mounted volume or `/tmp`. Embedded database files need a volume path such as `/srv/data/app.db`, with a volume mounted at `data`.
- Workers (no public HTTP) are fine: omit `port`, and keep the process in the foreground.
- Logs are the process stdout/stderr; use `services logs` to read them.

## Platform rules that apply to every code runtime

- Web service: set `type` to `web` and `port` (platform default for your own code is 3000). The platform exports `PORT` with that value. The process must listen on `0.0.0.0:$PORT`, never `127.0.0.1`. A `worker` has no port and no inbound traffic.
- `/srv` (the checked-out source plus build output) is read-only at run time. Install dependencies and generate assets in `build_script`, not at start. Persistent data goes on a volume mounted under `/srv/<mount path>` (create it with `volumes create`). `/tmp` and `/var/tmp` are scratch and vanish when the cell is replaced.
- A service with a volume runs exactly one cell and has a short interruption on each deploy. Without a volume, new cells start before old ones stop.
- `build_script` runs after checkout from the working directory (`root_dir`) with the service's environment. A failing command aborts the deploy and the previous release keeps running. Defaults: 5 minute limit and 1 GB disk outside `/srv` and the build cache. Never start daemons or watchers in the build; they are killed when it ends. `$ANGEL_BUILD_CACHE` is a directory that survives between builds for custom caches.
- `entrypoint` is the start command. It runs from the working directory and must stay in the foreground.
- Repository service: set `repo_url`, `ref`, optional `root_dir`, `build_script`, `entrypoint`. Private repositories use a Git secret (`git_secret`), never credentials in the URL. Code editor service: set `source_filename` (one filename, no directories) and `source_code` (single file, up to 512 KB). A service uses either a repository or the editor, never both.
- The runtime cannot be changed after creation. Environment variables: `services set-env` replaces the whole list, so send every variable to keep. Mark credentials `secret`, and use `"stage": "build"` for variables the build needs.
- Before creating, read `platform runtimes --runtime <slug> --format json` for the exact `example_*` fields and the smallest tier per model. Use the smallest tier unless the user asks otherwise. Then follow `service-create` and `service-deploy`.
- If `stay_current` is on, the service is rebuilt automatically when this runtime is upgraded, so builds must be reproducible.
