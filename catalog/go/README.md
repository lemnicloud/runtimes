# go

`setup/000.sh` downloads the pinned FreeBSD amd64 tarball, verifies the manifest's SHA-256 digest, and extracts it to `/usr/local/go`. `go` and `gofmt` are linked into `/usr/local/bin`. An existing `/usr/local/go` is removed first.

## Environment

`CGO_ENABLED=0`
