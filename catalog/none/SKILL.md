---
name: use-runtime-none
description: Runtime guide for the none runtime: a minimal FreeBSD environment for static binaries and shell scripts, with no compiler or interpreter. Load when deploying a prebuilt binary, a shell worker, or a downloaded release such as Caddy.
---

# None runtime

## What it is
- Minimal environment on `base-15-1-r7` with no language runtime, no compiler, and no preset environment. Runs with shell `/usr/local/bin/angelcloud-shell`. It sorts last in the runtime list.
- No minimum CPU or memory beyond the tier, and it is not on-demand eligible. Not private, not compiled.
- Available tools (from the base): `sh`, `fetch`, `curl`, `wget`, `tar`, `jq`, `git`, `rsync`, `socat`.
- Use a real language runtime (go, node-24, bun, python-3, php-8) when writing code in that language. Use none only for static binaries or scripts.

## Build and start
- Editor starter: file `start.sh`, start command `sh start.sh`. It is a loop that prints a line every 10 minutes and listens on no port.
- Repository: commit an executable file and start it with `./name` (make sure the executable bit is committed). There is no example build script.
- The editor holds one file up to 512 KB, so binaries belong in Git or are downloaded in the build script.

## Bring a binary
- Cross compile a static FreeBSD amd64 binary: `GOOS=freebsd GOARCH=amd64 CGO_ENABLED=0 go build -o app .` (Rust target `x86_64-unknown-freebsd`, Zig `x86_64-freebsd`). Commit `app`, start with `./app`.
- Or download a pinned release in the build script, for example Caddy:
```sh
set -e
VERSION=2.11.9
curl -fsSL "https://github.com/caddyserver/caddy/releases/download/v${VERSION}/caddy_${VERSION}_freebsd_amd64.tar.gz" | tar -xzf - caddy
chmod +x caddy
```
Start a static site with `./caddy file-server --listen "0.0.0.0:${PORT}" --root public`. Check the release has a FreeBSD amd64 asset first (official PocketBase releases do not; use the `pocketbase` runtime instead).
- Keep a custom download cache in `$ANGEL_BUILD_CACHE`.

## Port and binding
Default port 3000, exported as `PORT` when the service has a port. HTTP servers must bind `0.0.0.0:$PORT`. A worker (no public HTTP) can be a foreground shell loop; never daemonize.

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
