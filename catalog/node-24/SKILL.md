---
name: use_runtime_node_24
description: Runtime guide for Node.js 24 services: Node 24.22.3 with npm and yarn, build and start commands, PORT binding, and pitfalls. Load when creating, configuring, deploying, or debugging a service on the node-24 runtime.
---

# Node.js 24 runtime

## What it is
- Code runtime based on `base-15-1-r7`. Packages: `node24-24.22.3`, `npm-node24`, `yarn-node24`. Runs as user `node`, shell `/usr/local/bin/angelcloud-shell`.
- Environment preset: `NODE_REPL_HISTORY` is empty, so a `node` REPL in Shell writes no history file.
- Minimum 0.5 CPU and 512 MB. On-demand eligible (public web only). Not private, no volume required, not compiled.
- `pnpm` is not in the package list. Use npm or yarn, or verify any other package manager in a build before relying on it.

## Build and start
| Setting | Repository service | Code editor service |
| --- | --- | --- |
| Start command | `node src/index.js` (example) | `node index.js` |
| Source file | your repo | `index.js` |
| Build script | `npm install` (example) | empty |

Use `npm ci` for reproducible builds when a lockfile exists, and run `npm run build` for TypeScript or bundled apps, then start the compiled output (for example `node dist/index.js`).

## Port and binding
Default service port 3000, exported as `PORT`. Always bind `0.0.0.0`:
```js
const http = require('node:http');
const port = Number(process.env.PORT || 3000);
http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end('Hello from angelbase!\n');
}).listen(port, '0.0.0.0', () => console.log(`Listening on port ${port}`));
```
Frameworks: Express `app.listen(port, '0.0.0.0')`, Next.js `next start -H 0.0.0.0 -p $PORT`, Vite preview `--host 0.0.0.0 --port $PORT`.

## Pitfalls
- `node_modules` must be produced by the build. Do not install at start (`/srv` is read-only).
- Set `NODE_ENV=production` as a build and run variable when the framework needs it (`stage: build` for the build).
- Native addons need to compile on FreeBSD; prefer pure JavaScript packages. Prebuilt Linux binaries will not work.
- Persist uploads and databases on a volume, never in `/srv` or the working tree.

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
