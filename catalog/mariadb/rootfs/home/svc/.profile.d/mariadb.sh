if [ "${MARIADB_ROOT_PASSWORD+x}" = x ]; then
    flat=$(printf '%s' "$MARIADB_ROOT_PASSWORD" | tr -d '\n')
    [ "$flat" = "$MARIADB_ROOT_PASSWORD" ] || return
    dir="${TMPDIR:-/tmp}/angelcloud-mariadb-$(id -u)"
    if mkdir -p "$dir" && chmod 700 "$dir"; then
        escaped=$(printf '%s' "$MARIADB_ROOT_PASSWORD" | sed 's/\\/\\\\/g; s/"/\\"/g')
        old_umask=$(umask)
        umask 077
        printf '%s\n' '[client]' 'user=root' "password=\"${escaped}\"" 'socket=/tmp/mysql.sock' "port=${PORT:-3306}" > "$dir/my.cnf"
        umask "$old_umask"
        export MYSQL_HOME="$dir"
        export MYSQL_HISTFILE=/dev/null
    fi
fi
