set -eu

base=https://github.com/pocket-id/pocket-id/releases/latest/download
name=pocket-id_freebsd_amd64

fetch -qo "/tmp/${name}" "${base}/${name}"
fetch -qo /tmp/pocket-id-checksums.txt "${base}/checksums.txt"

actual=$(sha256 -q "/tmp/${name}")
line=$(grep "  ${name}$" /tmp/pocket-id-checksums.txt || true)
expected=${line%% *}
[ -n "$expected" ] || { echo "pocket-id: no checksum for ${name}" >&2; exit 1; }
[ "$expected" = "$actual" ] || { echo "pocket-id: checksum mismatch" >&2; exit 1; }

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}" /usr/local/bin/pocket-id

rm -f "/tmp/${name}" /tmp/pocket-id-checksums.txt