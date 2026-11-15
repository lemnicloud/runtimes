# postgresql

`angelcloud-postgres` runs Postgres in the foreground.

A volume has to be mounted at `/srv/data`. Without it the script exits. The data directory is `PGDATA`, default `/srv/data/pgdata`.

On first start, when `$PGDATA/PG_VERSION` is missing, the script runs `initdb`. `POSTGRES_PASSWORD` is required then. `POSTGRES_USER` defaults to `postgres`. The password is written to `/srv/data/.initdb-password` mode `0600` and removed afterwards, including when `initdb` fails. Local and host auth are `scram-sha-256`, and every address is allowed in `pg_hba.conf`.

Postgres then listens on all interfaces, port `PORT` or 5432, with no unix socket. Logs go to stderr. Shared memory type is `sysv`.

`/home/svc/.profile.d/postgres.sh` is sourced by the base login profile. When `POSTGRES_PASSWORD` is set, `psql` talks to `127.0.0.1` as `POSTGRES_USER` (default `postgres`) on `PORT` (default 5432). History is not saved.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `PGDATA` | `/srv/data/pgdata` | data directory |
| `POSTGRES_PASSWORD` | required on first start | superuser password |
| `POSTGRES_USER` | `postgres` | superuser name |
| `PORT` | `5432` | listen port |
