# php-8-apache

`angelcloud-php-apache <docroot>` serves a PHP application with Apache and PHP-FPM.

The docroot is resolved against the current directory, which is the service's `/srv/<root_dir>`. Apache listens on `PORT` and hands `.php` to PHP-FPM over a unix socket. Both configuration files are written in the work directory, so a service never touches `/usr/local/etc`, and every service gets its own.

The script stays in the foreground and supervises both processes. `SIGTERM` shuts Apache down, quits PHP-FPM, and exits 0. The exit status is 1 when configuration is wrong or either process stops.

## Logging

Everything PHP writes (echo output, warnings, fatals) goes to the service's stdout. So does Apache's error log. Apache writes no request log.

The cell has no `/dev/stdout`, and the root filesystem is read-only. Each server logs to a fifo in the work directory, and the script drains those fifos onto stdout. The main server `ErrorLog` is that fifo too. Without it, the FreeBSD build opens `/var/log/httpd-error.log` and refuses to start. `AcceptFilter` is `none`, because the jail has no `httpready` filter.

## User and port

The service runs as an unprivileged user (UID 1000), so Apache and PHP-FPM run as that user too. `PORT` must be 1024 or higher, unless the process is root.

`.htaccess` works. The document root is `AllowOverride All`, so the application's own rewrite rules are read per request.

PHP session files and upload temporaries stay in the work directory. `clear_env` is off, so the service's environment (database URLs and the like) reaches the workers. Worker stdout is caught by the master and written to the error log, which is how `echo` reaches the service's stdout.

## OPcache

OPcache is enabled for PHP-FPM by default, with timestamp validation every 120
seconds. PHP 8.5 includes OPcache in the PHP binary; no additional package or
`zend_extension` directive is needed. Settings are passed to PHP-FPM at startup.

`PHP_OPCACHE_REVALIDATE_FREQ` controls how often requests check cached scripts for
changes. It is not a cache eviction TTL: unchanged scripts remain cached. Set it
to `0` to check on every request, or set `PHP_OPCACHE_ENABLE=0` to disable caching.
If `PHP_OPCACHE_VALIDATE_TIMESTAMPS=0`, cached scripts are not checked for changes
and the interval is ignored; restart PHP-FPM or explicitly invalidate the cache
to pick up edits. These settings apply when the service starts; PHP CLI retains
its own defaults.

## Work directory

Default `/tmp/.angelcloud-php-apache`. Override with `ANGEL_PHP_WORKDIR`.

The script writes only there:

- `php-fpm.conf` and `httpd.conf`
- `php-fpm.sock`, `php-fpm.pid`, `httpd.pid`
- `php-fpm.log` and `apache-error.log`, the fifos that carry logs to stdout
- `run/`, which holds Apache's scoreboard and its lock files
- `sessions/` and `uploads/`

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | required | the port Apache listens on |
| `PHP_FPM_PM_CONTROL` | `ondemand` | `static`, `ondemand`, or `dynamic` |
| `PHP_FPM_PM_MAX_CHILDREN` | `5` | `pm.max_children` |
| `PHP_FPM_PM_START_SERVERS` | `2` | `pm.start_servers` (dynamic only) |
| `PHP_FPM_PM_MIN_SPARE_SERVERS` | `2` | `pm.min_spare_servers` (dynamic only) |
| `PHP_FPM_PM_MAX_SPARE_SERVERS` | `3` | `pm.max_spare_servers` (dynamic only) |
| `PHP_FPM_PM_PROCESS_IDLE_TIMEOUT` | `10s` | ondemand only |
| `PHP_FPM_MAX_REQUESTS` | `500` | `pm.max_requests` |
| `PHP_ERROR_REPORTING` | `E_ALL` | `error_reporting`, ini syntax |
| `PHP_DISPLAY_ERRORS` | `Off` | `On` or `Off` |
| `PHP_MEMORY_LIMIT` | `128M` | `memory_limit` |
| `PHP_MAX_EXECUTION_TIME` | `30` | `max_execution_time` |
| `PHP_OPCACHE_ENABLE` | `1` | enable OPcache for PHP-FPM (`0` or `1`) |
| `PHP_OPCACHE_VALIDATE_TIMESTAMPS` | `1` | check cached scripts for changes (`0` or `1`) |
| `PHP_OPCACHE_REVALIDATE_FREQ` | `120` | seconds between file-change checks; nonnegative integer, `0` checks each request |
| `PHP_FPM_REQUEST_TIMEOUT` | `0` | `request_terminate_timeout`, `0` is no limit |
| `PHP_SESSION_SAVE_PATH` | work directory `sessions/` | `session.save_path` |
| `PHP_UPLOAD_TMP_DIR` | work directory `uploads/` | `upload_tmp_dir` |
| `ANGEL_PHP_FPM` | `/usr/local/sbin/php-fpm` | the php-fpm binary |
| `ANGEL_HTTPD` | `/usr/local/sbin/httpd` | the httpd binary |
| `ANGEL_APACHE_MODDIR` | `/usr/local/libexec/apache24` | Apache modules |
| `ANGEL_APACHE_SERVERROOT` | `/usr/local/etc/apache24` | Apache `ServerRoot` |
| `ANGEL_PHP_WORKDIR` | `/tmp/.angelcloud-php-apache` | the work directory |
| `ANGEL_APACHE_INCLUDE` | | a file Included inside the vhost |
| `ANGEL_SERVER_NAME` | `localhost` | `ServerName` |
| `ANGEL_SERVER_ADMIN` | `admin@localhost` | `ServerAdmin` |
| `ANGEL_APACHE_TIMEOUT` | `60` | `Timeout` |
| `ANGEL_APACHE_KEEPALIVE_TIMEOUT` | `5` | `KeepAliveTimeout` |
| `ANGEL_APACHE_MAX_KEEPALIVE_REQUESTS` | `100` | `MaxKeepAliveRequests` |

Pool directives that do not apply to the selected mode are left out, so PHP-FPM does not warn.

This tree does not install packages. It expects `php-fpm` and `httpd` on the paths above. Entrypoint: `angelcloud-php-apache public`.
