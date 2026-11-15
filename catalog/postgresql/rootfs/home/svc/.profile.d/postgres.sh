export PGHOST=/tmp/postgres
export PGPORT="${PORT:-5432}"
export PGDATABASE="${PGDATABASE:-postgres}"
_angel_pguser="${POSTGRES_USER:-postgres}"
if [ -r "${PGDATA:-/srv/data/pgdata}/.angelcloud-user" ]; then
    IFS= read -r _angel_pguser < "${PGDATA:-/srv/data/pgdata}/.angelcloud-user" || :
fi
export PGUSER="${PGUSER:-$_angel_pguser}"
export PSQL_HISTORY=/dev/null
unset _angel_pguser
