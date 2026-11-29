set -eu

repo=lemnicloud/vaultwarden-freebsd-build
ver=${VERSION#v}
name="vaultwarden-v${ver}-freebsd-amd64"
base="https://github.com/${repo}/releases/download/${VERSION}"

fetch -qo "/tmp/${name}.tar.zst" "${base}/${name}.tar.zst"
sha256 -c "$VERSION_SHA256" "/tmp/${name}.tar.zst"

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.tar.zst" -C /tmp

mkdir -p /usr/local/bin /usr/local/share
install -m 755 "/tmp/${name}/vaultwarden" /usr/local/bin/vaultwarden
rm -rf /usr/local/share/web-vault
cp -R "/tmp/${name}/web-vault" /usr/local/share/web-vault

rm -rf "/tmp/${name}" "/tmp/${name}.tar.zst"
