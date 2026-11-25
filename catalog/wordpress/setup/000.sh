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
fetch -q -o "$work/wp-cli.phar" https://github.com/wp-cli/wp-cli/releases/download/v2.12.0/wp-cli-2.12.0.phar
[ "$(sha256 -q "$work/wp-cli.phar")" = ce34ddd838f7351d6759068d09793f26755463b4a4610a5a5c0a97b68220d85c ]
mkdir -p /usr/local/share/wordpress-seed /usr/local/libexec
tar -xzf "$work/wordpress.tar.gz" -C /usr/local/share
mv /usr/local/share/wordpress/wp-content /usr/local/share/wordpress-seed/wp-content
ln -s /srv/wp-content /usr/local/share/wordpress/wp-content
cp /usr/local/share/angelcloud/wordpress/wp-config.php /usr/local/share/wordpress/wp-config.php
cp "$work/wp-cli.phar" /usr/local/libexec/wp-cli.phar
chmod 0644 /usr/local/libexec/wp-cli.phar
