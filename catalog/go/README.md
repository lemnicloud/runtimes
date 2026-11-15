# go

`setup/000.sh` reads the current version from `https://go.dev/VERSION?m=text`, downloads the FreeBSD amd64 tarball and its sha256, and extracts it to `/usr/local/go`. `go` and `gofmt` are linked into `/usr/local/bin`. An existing `/usr/local/go` is removed first.

## Environment

`CGO_ENABLED=0`
