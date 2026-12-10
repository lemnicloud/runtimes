---
name: use-runtime-go
description: Go.
---

# Go

Builds a Go program and runs only the compiled binary. Pick it for any Go project with a `main` package.

## Prepare the project

- Listen on all interfaces and the port in the `PORT` variable, for example `http.ListenAndServe(":"+os.Getenv("PORT"), nil)`. Don't listen on `127.0.0.1`.
- Commit `go.mod` and `go.sum`. Without `go.mod`, the build creates a throwaway module, which only suits a program with no dependencies.
- Only the binary ships; the rest of the repository isn't there at run time. Embed templates, static files, and migrations with `embed`. If the app must read files from the repository at run time, create the service with `--compiled=false`.
- cgo is off and there is no C compiler. Packages that need cgo, such as `github.com/mattn/go-sqlite3`, don't build; use pure Go alternatives such as `modernc.org/sqlite`. Don't set `CGO_ENABLED=1`: cgo builds then fail.
- The app can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced.
- Builds have a time limit, 5 minutes by default for the namespace. The service redeploys on its own when the runtime is upgraded (Stay Current is on by default), so keep builds reproducible.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "go"]
```

`service create` fills in the build script, the start command `./target`, and the compiled settings. Don't pass them unless the code needs something else.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "go", "--tier", "<tier>", "--repo", "<url>"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

When the `main` package is in a subdirectory, keep the output name `target`:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "go", "--tier", "<tier>", "--repo", "<url>", "--build", "go build -trimpath -ldflags=\"-s -w\" -o target ./cmd/app"]
```

For a single file in the Code editor, use `main.go`. Only the standard library is available there. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "go", "--tier", "<tier>", "--source-filename", "main.go", "--source-code", "<code>"]
```

A background process with no HTTP server is a worker: add `"--type", "worker"` and keep it in the foreground.

## Everyday tasks

- Set variables: `["env", "set", "web", "DATABASE_URL=...", "--secret", "DATABASE_URL"]`. The service redeploys with them.
- Keep files the app writes on a volume, and use the absolute path `/srv/data`:

```json
["--namespace", "<slug>", "volume", "create", "web-data", "--service", "web", "--mount", "data", "--size", "1024"]
```

- Read logs with `service logs web` and build output with `release log web`.

## Troubleshooting

- Build fails with cgo or C compiler errors: a dependency needs cgo. Switch to a pure Go package. Code that truly needs cgo must be built elsewhere as a static FreeBSD amd64 binary and deployed on the `none` runtime.
- `open templates/...: no such file or directory` at run time: only the binary ships. Use `embed`, or set `--compiled=false` with `service update` and redeploy.
- Build times out: the build limit is set per namespace, 5 minutes by default. Trim dependencies or build less.
- Service never becomes healthy: the app listens on a fixed port or on `127.0.0.1`. Read `PORT` and listen on all interfaces.
