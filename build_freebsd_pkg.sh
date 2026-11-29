#!/bin/sh
set -eu

output=${1:?Pass the output path for the pkg binary}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/build"

# FreeBSD pkg 2.9.4, also built on Ubuntu in upstream CI.
revision=63c15f0f7b01d13b6f19d2cc0d33a65d061addd5
curl -fsSL --retry 2 --connect-timeout 15 --max-time 180 \
    "https://codeload.github.com/freebsd/pkg/tar.gz/$revision" -o "$work/pkg.tar.gz"
(
    cd "$work"
    printf '%s\n' 'a2bf71f4e7b3b27984711f495c0c0391917eb7d59faa57bbd792ee8909a117cc  pkg.tar.gz' | sha256sum -c -
    tar -xzf pkg.tar.gz
    cd build
    "../pkg-$revision/configure" --with-libarchive.pc --with-openssl.pc
    make -j "$(getconf _NPROCESSORS_ONLN)"
)

mkdir -p "$(dirname "$output")"
install -m 0755 "$work/build/src/pkg" "$output"
