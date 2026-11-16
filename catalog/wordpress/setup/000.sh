#!/bin/sh
set -eu
umask 022
work=$(mktemp -d /tmp/angelcloud-wordpress-build.XXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
fetch -q -o "$work/wordpress.tar.gz" https://wordpress.org/wordpress-7.1.4.tar.gz
[ "$(sha256 -q "$work/wordpress.tar.gz")" = 881e53a4681ff2cd911651b11cccdede5ae477ddf0765af5d6a1a8b219a1d835 ]
fetch -q -o "$work/wp-cli.phar" https://github.com/wp-cli/wp-cli/releases/download/v2.12.0/wp-cli-2.12.0.phar
[ "$(sha256 -q "$work/wp-cli.phar")" = ce34ddd838f7351d6759068d09793f26755463b4a4610a5a5c0a97b68220d85c ]
mkdir -p /usr/local/share/wordpress-seed /usr/local/libexec
tar -xzf "$work/wordpress.tar.gz" -C /usr/local/share
mv /usr/local/share/wordpress/wp-content /usr/local/share/wordpress-seed/wp-content
ln -s /srv/wp-content /usr/local/share/wordpress/wp-content
cp /usr/local/share/angelcloud/wordpress/wp-config.php /usr/local/share/wordpress/wp-config.php
cp "$work/wp-cli.phar" /usr/local/libexec/wp-cli.phar
chmod 0644 /usr/local/libexec/wp-cli.phar
