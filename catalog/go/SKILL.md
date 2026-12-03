---
name: use-runtime-go
description: Runtime guide for Go services: Go 1.27.4, CGO_ENABLED=0 limits, compiled binary build and start, PORT binding. Load when creating, configuring, deploying, or debugging a service on the go runtime.
---

# Go runtime

## What it is
- Code runtime based on `base-15-1-r7`. Go 1.27.4 extracted to `/usr/local/go`; `go` and `gofmt` linked into `/usr/local/bin`. Runs as user `go`, shell `/usr/local/bin/angelcloud-shell`.
- Environment preset: `CGO_ENABLED=0`. There is no C compiler, so setting `CGO_ENABLED=1` does nothing useful.
- Minimum 0.5 CPU and 512 MB. On-demand eligible (public web only). Not private, no volume required.
- `compiled_default` is true: set `compiled: true` and `target_binary: ./target` so only the binary is shipped. Turn compiled off only if the app needs files at run time (templates, assets, migrations read from disk).

## Build and start
- Build script (prefilled by default):
```sh
[ -f go.mod ] || go mod init example.com/app
go build -trimpath -ldflags="-s -w" -o target .
```
- Start command: `./target` (both editor and repository). Binary path: `./target`.
- Editor source file: `main.go`. For a repository with the main package in a subdirectory, change the build to `go build -o target ./cmd/app` and keep `./target`.
- Embed templates and static files with `embed` so a compiled binary is self contained.

## Port and binding
Default service port 3000, exported as `PORT`. The starter listens with `http.ListenAndServe(":"+port, nil)`, which binds all interfaces. If you hardcode a different port in code, set the service port to match.

## CGO limits
Packages that need cgo do not build (for example cgo-based database drivers). Use pure Go drivers instead. The standard library uses its pure Go DNS resolver. For code that truly needs cgo, build a static FreeBSD amd64 binary elsewhere and deploy it on the `none` runtime.

## Pitfalls
- A build over 5 minutes fails; the module cache is kept in the build cache automatically.
- Persist data on a volume (for example mounted at `data`, path `/srv/data`). Remember that with compiled on, the rest of `/srv` does not exist at run time, only the binary and the volume.
- Cross compiling is not needed: the build runs on FreeBSD amd64 and produces the right target.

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
