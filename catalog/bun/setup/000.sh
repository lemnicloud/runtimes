set -eu

name=bun-freebsd-x64
base=https://github.com/oven-sh/bun/releases/latest/download

fetch -qo "/tmp/${name}.zip" "${base}/${name}.zip"
fetch -qo /tmp/bun-SHASUMS256.txt "${base}/SHASUMS256.txt"

actual=$(sha256 -q "/tmp/${name}.zip")
line=$(grep "  ${name}.zip$" /tmp/bun-SHASUMS256.txt || true)
expected=${line%% *}
[ -n "$expected" ] || { echo "bun: no checksum for ${name}.zip" >&2; exit 1; }
[ "$expected" = "$actual" ] || { echo "bun: checksum mismatch" >&2; exit 1; }

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.zip" -C /tmp

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}/bun" /usr/local/bin/bun
ln -sfn bun /usr/local/bin/bunx

rm -rf "/tmp/${name}" "/tmp/${name}.zip" /tmp/bun-SHASUMS256.txt