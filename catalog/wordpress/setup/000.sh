#!/bin/sh
set -eu
umask 022
work=$(mktemp -d /tmp/angelcloud-wordpress-build.XXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
fetch -q -o "$work/wordpress.tar.gz" "https://downloads.wordpress.org/release/wordpress-${VERSION}.tar.gz"
sha256 -c "$VERSION_SHA256" "$work/wordpress.tar.gz"
# WP-CLI's builds repository holds the latest stable phar. Its sha512 comes from the
# same origin, so like WordPress's it only catches corruption.
wpcli=https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar
fetch -q -o "$work/wp-cli.phar" "$wpcli/wp-cli.phar"
fetch -q -o "$work/wp-cli.phar.sha512" "$wpcli/wp-cli.phar.sha512"
expected=$(awk '{print $1; exit}' "$work/wp-cli.phar.sha512")
case $expected in
*[!0-9a-f]*|'') echo "wp-cli: unexpected checksum: ${expected:-empty}" >&2; exit 1 ;;
esac
[ "${#expected}" -eq 128 ] || { echo "wp-cli: unexpected checksum length" >&2; exit 1; }
[ "$(sha512 -q "$work/wp-cli.phar")" = "$expected" ] || { echo "wp-cli: checksum mismatch" >&2; exit 1; }
mkdir -p /usr/local/share/wordpress-seed /usr/local/libexec
tar -xzf "$work/wordpress.tar.gz" -C /usr/local/share
mv /usr/local/share/wordpress/wp-content /usr/local/share/wordpress-seed/wp-content
ln -s /srv/wp-content /usr/local/share/wordpress/wp-content
cp /usr/local/share/angelcloud/wordpress/wp-config.php /usr/local/share/wordpress/wp-config.php
cp "$work/wp-cli.phar" /usr/local/libexec/wp-cli.phar
chmod 0644 /usr/local/libexec/wp-cli.phar
