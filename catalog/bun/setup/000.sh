set -eu

name=bun-freebsd-x64
base="https://github.com/oven-sh/bun/releases/download/bun-v${VERSION}"

fetch -qo "/tmp/${name}.zip" "${base}/${name}.zip"
sha256 -c "$VERSION_SHA256" "/tmp/${name}.zip"

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.zip" -C /tmp

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}/bun" /usr/local/bin/bun
ln -sfn bun /usr/local/bin/bunx

rm -rf "/tmp/${name}" "/tmp/${name}.zip"
