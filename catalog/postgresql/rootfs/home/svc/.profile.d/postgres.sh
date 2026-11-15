if [ "${POSTGRES_PASSWORD+x}" = x ]; then
    export PGHOST=127.0.0.1
    export PGUSER="${POSTGRES_USER:-postgres}"
    export PGPASSWORD="$POSTGRES_PASSWORD"
    export PGPORT="${PORT:-5432}"
    export PSQL_HISTORY=/dev/null
fi
