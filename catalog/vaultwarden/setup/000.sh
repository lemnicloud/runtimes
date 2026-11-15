set -eu

repo=lemnicloud/vaultwarden-freebsd-build

fetch -qo /tmp/vaultwarden-release.json "https://api.github.com/repos/${repo}/releases/latest"
tag=$(tr -d ' "' < /tmp/vaultwarden-release.json | tr ',' '\n' | grep '^tag_name:' | head -n 1 | cut -d: -f2-)
[ -n "$tag" ] || { echo "vaultwarden: GitHub returned no release tag" >&2; exit 1; }

ver=${tag#v}
name="vaultwarden-v${ver}-freebsd-amd64"
base="https://github.com/${repo}/releases/download/${tag}"

fetch -qo "/tmp/${name}.tar.zst" "${base}/${name}.tar.zst"
fetch -qo "/tmp/${name}.tar.zst.sha256" "${base}/${name}.tar.zst.sha256"

actual=$(sha256 -q "/tmp/${name}.tar.zst")
read -r expected _ < "/tmp/${name}.tar.zst.sha256" || expected=
[ -n "$expected" ] || { echo "vaultwarden: checksum file is empty" >&2; exit 1; }
[ "$expected" = "$actual" ] || { echo "vaultwarden: checksum mismatch" >&2; exit 1; }

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.tar.zst" -C /tmp

mkdir -p /usr/local/bin /usr/local/share
install -m 755 "/tmp/${name}/vaultwarden" /usr/local/bin/vaultwarden
rm -rf /usr/local/share/web-vault
cp -R "/tmp/${name}/web-vault" /usr/local/share/web-vault

rm -rf "/tmp/${name}" "/tmp/${name}.tar.zst" "/tmp/${name}.tar.zst.sha256" /tmp/vaultwarden-release.json