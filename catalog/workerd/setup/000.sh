set -eu

repo=lemnicloud/workerd-freebsd-build
name="workerd-v${VERSION}-freebsd-amd64"
base="https://github.com/${repo}/releases/download/v${VERSION}"

fetch -qo "/tmp/${name}.tar.zst" "${base}/${name}.tar.zst"
sha256 -c "$VERSION_SHA256" "/tmp/${name}.tar.zst"

rm -rf "/tmp/${name}"
tar -xf "/tmp/${name}.tar.zst" -C /tmp

mkdir -p /usr/local/bin /usr/local/libexec/angelbase-workerd
install -m 755 "/tmp/${name}/workerd" /usr/local/bin/workerd

# The default compatibility date and the version the npm `workerd` shim reports
# (npm-hooks.cjs). `workerd --version` prints "workerd <compatibility date>", and newer
# releases add the V8 version on a second line.
date=$(/usr/local/bin/workerd --version | awk '$1 == "workerd" { print $NF; exit }')
case "$date" in
[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;;
*) echo "unexpected workerd --version output: $date" >&2; exit 1 ;;
esac
printf '{"version":"%s","compatibilityDate":"%s"}\n' "$VERSION" "$date" \
    > /usr/local/libexec/angelbase-workerd/workerd.json
chmod 644 /usr/local/libexec/angelbase-workerd/workerd.json

rm -rf "/tmp/${name}" "/tmp/${name}.tar.zst"
