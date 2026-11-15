# mariadb

`angelcloud-mariadb` runs MariaDB in the foreground.

A volume has to be mounted at `/srv/data`. Without it the script exits. The data directory is `MARIADB_DATADIR`, default `/srv/data/mysql`.

On first start, when `$MARIADB_DATADIR/mysql` is missing, the script runs `mariadb-install-db` and sets the root password. `MARIADB_ROOT_PASSWORD` is required then. That password is set for local root and for root connecting from the network, and it is set before the server listens. A failed first start removes the data directory so the next start can try again.

The server listens on all IPv4 addresses, port `PORT` or 3306. The socket is `/tmp/mysql.sock` and the pid file is `/tmp/mysql.pid`. The jail root is read-only, and the service user cannot write `/var/run`, which is where the FreeBSD package expects the socket. Logs go to stderr. Native AIO is off. Host names are not resolved.

`/usr/local/etc/mysql/my.cnf` points client tools at that socket. The server is started with `--no-defaults`, so it does not read that file.

`/home/svc/.profile.d/mariadb.sh` is sourced by the base login profile. When `MARIADB_ROOT_PASSWORD` is set, it writes a client defaults file under `/tmp` and points `MYSQL_HOME` at it. `mariadb` then connects as root through `/tmp/mysql.sock`, on `PORT` (default 3306). History is not saved. The runtime shell has to be `/usr/local/bin/angelcloud-shell`, so that profile is read.

Package `mariadb118-server` (MariaDB 11.8). Give the runtime a FreeBSD base parent, or set `base_packages` to `FreeBSD-set-minimal-jail` when it has none. Application fields: entrypoint `/usr/local/bin/angelcloud-mariadb`, port `3306`, private, volume path `data`, shell `/usr/local/bin/angelcloud-shell`. `MARIADB_ROOT_PASSWORD` is a secret, immutable, described as the root password used only the first time the database is created. Smoke test: `/usr/local/libexec/mariadbd --version`.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `MARIADB_DATADIR` | `/srv/data/mysql` | data directory, must stay under `/srv/data` |
| `MARIADB_ROOT_PASSWORD` | required on first start | root password |
| `PORT` | `3306` | listen port |
