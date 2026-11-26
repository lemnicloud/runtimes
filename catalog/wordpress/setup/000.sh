#!/bin/sh
set -eu
umask 022
work=$(mktemp -d /tmp/angelcloud-wordpress-build.XXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
# The latest release is installed on purpose. The sha1 comes from the same
# origin, so it only catches corruption.
fetch -q -o "$work/wordpress.tar.gz" https://wordpress.org/latest.tar.gz
fetch -q -o "$work/wordpress.tar.gz.sha1" https://wordpress.org/latest.tar.gz.sha1
# The file has no trailing newline, so read would fail; take the first field.
expected=$(awk '{print $1; exit}' "$work/wordpress.tar.gz.sha1")
case $expected in
*[!0-9a-f]*|'') echo "wordpress: unexpected checksum: ${expected:-empty}" >&2; exit 1 ;;
esac
[ "${#expected}" -eq 40 ] || { echo "wordpress: unexpected checksum length" >&2; exit 1; }
[ "$(sha1 -q "$work/wordpress.tar.gz")" = "$expected" ] || { echo "wordpress: checksum mismatch" >&2; exit 1; }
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
