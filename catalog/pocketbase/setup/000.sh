set -eu

repo=lemnicloud/pocketbase-freebsd-build

fetch -qo /tmp/pocketbase-release.json "https://api.github.com/repos/${repo}/releases/latest"
tag=$(tr -d ' "' < /tmp/pocketbase-release.json | tr ',' '\n' | grep '^tag_name:' | head -n 1 | cut -d: -f2-)
[ -n "$tag" ] || { echo "pocketbase: GitHub returned no release tag" >&2; exit 1; }

ver=${tag#v}
name="pocketbase-v${ver}-freebsd-amd64"
base="https://github.com/${repo}/releases/download/${tag}"

fetch -qo "/tmp/${name}.tar.zst" "${base}/${name}.tar.zst"
fetch -qo "/tmp/${name}.tar.zst.sha256" "${base}/${name}.tar.zst.sha256"

actual=$(sha256 -q "/tmp/${name}.tar.zst")
read -r expected _ < "/tmp/${name}.tar.zst.sha256" || expected=
[ -n "$expected" ] || { echo "pocketbase: checksum file is empty" >&2; exit 1; }
[ "$expected" = "$actual" ] || { echo "pocketbase: checksum mismatch" >&2; exit 1; }

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.tar.zst" -C /tmp

mkdir -p /usr/local/bin
install -m 755 "/tmp/${name}/pocketbase" /usr/local/bin/pocketbase

rm -rf "/tmp/${name}" "/tmp/${name}.tar.zst" "/tmp/${name}.tar.zst.sha256" /tmp/pocketbase-release.json