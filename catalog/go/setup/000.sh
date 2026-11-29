set -eu

archive="go${VERSION}.freebsd-amd64.tar.gz"

fetch -qo "/tmp/${archive}" "https://dl.google.com/go/${archive}"
sha256 -c "$VERSION_SHA256" "/tmp/${archive}"

rm -rf /usr/local/go
tar -xzf "/tmp/${archive}" -C /usr/local

mkdir -p /usr/local/bin
ln -sfn /usr/local/go/bin/* /usr/local/bin/

rm -f "/tmp/${archive}"
