---
name: use-runtime-none
description: No interpreter: prebuilt binaries, shell scripts.
---

# None

A minimal FreeBSD environment with no language runtime and no compiler. Pick it for a static FreeBSD amd64 binary or a shell script. When the code is written in Go, Node.js, Bun, Python, or PHP, use that language's runtime instead.

## Prepare the project

- Bring a static FreeBSD amd64 binary, or a `/bin/sh` script (there is no bash). Available tools include `sh`, `curl`, `fetch`, `tar`, `jq`, `git`, `rsync`, and `socat`.
- Cross-compile elsewhere, for example Go with `GOOS=freebsd GOARCH=amd64 CGO_ENABLED=0 go build -o app .`, Rust with target `x86_64-unknown-freebsd`, or Zig with `x86_64-freebsd`. Commit the binary with its executable bit set, or download it in the build.
- A web server listens on `0.0.0.0` and the port in the `PORT` variable. Don't listen on `127.0.0.1`.
- A process that listens on no port must be a worker (`--type worker`). Created as a web service, it never becomes ready.
- Keep the process in the foreground; never daemonize.
- Pin versions of anything the build downloads. The service redeploys on its own when the runtime is upgraded (Stay Current is on by default).
- The process can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced. A volume holds data only: programs can't run from it.

## Create and deploy

Read the runtime's tiers first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "none"]
```

From a repository, pass the start command. When `--start` is omitted, it is `./start.sh`. There is no default build.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "none", "--tier", "<tier>", "--repo", "<url>", "--start", "./app"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

To download a pinned release in the build instead of committing it, check that the release has a FreeBSD amd64 asset, then pass a build such as this one for Caddy:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "none", "--tier", "<tier>", "--repo", "<url>", "--build", "set -e; curl -fsSL https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_freebsd_amd64.tar.gz | tar -xzf - caddy; chmod +x caddy", "--start", "./caddy file-server --listen 0.0.0.0:$PORT --root public"]
```

The Code editor holds one script of up to 512 KB, started with `sh start.sh`. A script that only loops, like this starter, is a worker:

```json
["--namespace", "<slug>", "service", "create", "ticker", "--runtime", "none", "--tier", "<tier>", "--type", "worker", "--source-filename", "start.sh", "--source-code", "<script>"]
```

```sh
#!/bin/sh
while true; do
    echo "Hello from angelbase!"
    sleep 600
done
```

## Everyday tasks

- Set variables: `["env", "set", "web", "API_TOKEN=...", "--secret", "API_TOKEN"]`. The service redeploys with them.
- Keep data on a volume, at the absolute path `/srv/data`:

```json
["--namespace", "<slug>", "volume", "create", "web-data", "--service", "web", "--mount", "data", "--size", "1024"]
```

- Read logs with `service logs web` and build output with `release log web`.

## Troubleshooting

- A service that runs but never becomes ready: it listens on no port. Make it a worker (`--type worker`), or make it listen on `0.0.0.0` and `PORT`.
- `Permission denied` at start: the executable bit wasn't committed. Commit it, or add `chmod +x app` to the build.
- `Exec format error` or `not found` for a binary that exists: it was built for Linux, macOS, or another architecture, or it is dynamically linked. Build a static FreeBSD amd64 binary.
- Start fails right away: the script uses bash syntax. Use `/bin/sh` syntax.
- An official release has no FreeBSD build (PocketBase, for example): look for a ready-made runtime with `runtime list`, or build it from source elsewhere.
