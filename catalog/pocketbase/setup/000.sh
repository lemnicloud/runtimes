set -eu

repo=lemnicloud/pocketbase-freebsd-build
ver=${VERSION#v}
name="pocketbase-v${ver}-freebsd-amd64"
base="https://github.com/${repo}/releases/download/${VERSION}"

fetch -qo "/tmp/${name}.tar.zst" "${base}/${name}.tar.zst"
sha256 -c "$VERSION_SHA256" "/tmp/${name}.tar.zst"

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.tar.zst" -C /tmp

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}/pocketbase" /usr/local/bin/pocketbase

rm -rf "/tmp/${name}" "/tmp/${name}.tar.zst"
