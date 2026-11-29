set -eu

name=pocket-id_freebsd_amd64
base="https://github.com/pocket-id/pocket-id/releases/download/v${VERSION}"

fetch -qo "/tmp/${name}" "${base}/${name}"
sha256 -c "$VERSION_SHA256" "/tmp/${name}"

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}" /usr/local/bin/pocket-id

rm -f "/tmp/${name}"
