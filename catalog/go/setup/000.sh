set -eu

fetch -qo /tmp/go.version 'https://go.dev/VERSION?m=text'
version=$(sed -n '1p' /tmp/go.version)

case $version in
go[0-9]*) ;;
*) echo "go: unexpected version: ${version:-empty}" >&2; exit 1 ;;
esac

archive="${version}.freebsd-amd64.tar.gz"

fetch -qo "/tmp/${archive}" "https://dl.google.com/go/${archive}"
fetch -qo "/tmp/${archive}.sha256" "https://dl.google.com/go/${archive}.sha256"
sha256 -c "$(cat "/tmp/${archive}.sha256")" "/tmp/${archive}"

rm -rf /usr/local/go
tar -xzf "/tmp/${archive}" -C /usr/local

mkdir -p /usr/local/bin
ln -sfn /usr/local/go/bin/* /usr/local/bin/

rm -f /tmp/go.version "/tmp/${archive}" "/tmp/${archive}.sha256"
