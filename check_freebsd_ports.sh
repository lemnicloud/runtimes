#!/bin/sh
set -eu

pkg=${1:?Pass the path to the native pkg binary}
case "${FREEBSD_PORTS_BRANCH:-}" in
    latest|quarterly) ;;
    *) echo 'Set FREEBSD_PORTS_BRANCH to the branch used by your runners' >&2; exit 1 ;;
esac

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/db" "$work/repos" "$work/keys" "$work/keys/trusted" "$work/keys/revoked"

# FreeBSD releng/15.1 share/keys/pkg/trusted/pkg.freebsd.org.2013102301.
cat > "$work/keys/trusted/pkg.freebsd.org.2013102301" <<'EOF'
function: "sha256"
fingerprint: "b0170035af3acc5f3f3ae1859dc717101b4e6c1d0a794ad554928ca0cbb2f438"
EOF

cat > "$work/repos/FreeBSD.conf" <<EOF
FreeBSD-ports: {
  url: "pkg+https://pkg.FreeBSD.org/FreeBSD:15:amd64/$FREEBSD_PORTS_BRANCH",
  mirror_type: "srv",
  signature_type: "fingerprints",
  fingerprints: "$work/keys",
  enabled: yes
}
EOF

repo_pkg() {
    INSTALL_AS_USER=1 "$pkg" -o ABI=FreeBSD:15:amd64 -o OSVERSION=1501000 \
        -o "REPOS_DIR=$work/repos" -o "PKG_DBDIR=$work/db" "$@"
}

repo_pkg update -r FreeBSD-ports >&2
while read -r runtime package current; do
    candidate=$(repo_pkg rquery -U -r FreeBSD-ports '%v' "$package")
    [ -n "$candidate" ] || { echo "$package unavailable in FreeBSD-ports" >&2; exit 1; }
    if [ "$current" != '-' ]; then
        comparison=$(repo_pkg version -t "$candidate" "$current")
        if [ "$comparison" = '<' ]; then
            echo "$runtime: preserving newer pin $current instead of $candidate" >&2
            candidate=$current
        fi
    fi
    printf '%s %s\n' "$runtime" "$candidate"
done
