---
name: use_runtime_php_8_apache
description: Runtime guide for PHP services on Apache 2.4 and PHP-FPM 8.5 with .htaccess support: launcher usage, docroot, environment variables, OPcache, HTTPS detection. Load when creating, configuring, deploying, or debugging a service on the php-8-apache runtime.
---

# PHP (Apache) runtime

## What it is
- Code runtime on `base-15-1-r7` with Apache 2.4 (`apache24`) and PHP 8.5.13 via PHP-FPM over a unix socket. Runs as user `www-data` (UID 1000). Shell `/usr/local/bin/angelcloud-shell`.
- Minimum 0.5 CPU and 512 MB. On-demand eligible (public web only). Not private, not compiled.
- `.htaccess` is honored: the docroot is `AllowOverride All`, so rewrite rules are read per request. Use `php-8` (lighttpd) if you do not need `.htaccess`.

## Build and start
- Start command is the launcher: `angelcloud-php-apache <docroot>`. Editor starter: file `index.php`, command `angelcloud-php-apache /srv`. Repository with a public directory: `angelcloud-php-apache public`.
- The launcher stays in the foreground, supervises Apache and PHP-FPM, exits 1 on bad config or if either process stops, and exits 0 on SIGTERM. `PORT` is required and must be 1024 or higher.
- Directory index: `index.php`, `index.html`. Apache writes no request log; PHP output and the Apache error log go to service stdout.
- Generated configs (`httpd.conf`, `php-fpm.conf`), socket, pid files, sessions and uploads live in the work dir (default `/tmp/.angelcloud-php-apache`). Nothing writes `/usr/local/etc`.
- Extra Apache settings: `ANGEL_APACHE_INCLUDE` (file included in the vhost), `ANGEL_SERVER_NAME` (default `localhost`), `ANGEL_SERVER_ADMIN`, `ANGEL_APACHE_TIMEOUT` (60), `ANGEL_APACHE_KEEPALIVE_TIMEOUT` (5), `ANGEL_APACHE_MAX_KEEPALIVE_REQUESTS` (100).
- Starter code:
```php
<?php
header('Content-Type: text/plain; charset=UTF-8');
echo "Hello from angelbase!";
```

## PHP settings (environment variables)
PHP 8.5.13 with extensions: bcmath, curl, exif, fileinfo, ftp, gd, gmp, intl, mbstring, mysqli, pcntl, pdo_mysql, pdo_pgsql, APCu, imagick, pgsql, redis, soap, sockets, sodium, zip, zlib, bz2, posix. OPcache is built in.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | required (service port, default 3000) | listen port, 1024 to 65535 |
| `PHP_FPM_PM_CONTROL` | `ondemand` | `static`, `ondemand`, or `dynamic` |
| `PHP_FPM_PM_MAX_CHILDREN` | `5` | max workers |
| `PHP_FPM_PM_START_SERVERS` / `MIN_SPARE_SERVERS` / `MAX_SPARE_SERVERS` | `2` / `2` / `3` | dynamic mode only |
| `PHP_FPM_PM_PROCESS_IDLE_TIMEOUT` | `10s` | ondemand only |
| `PHP_FPM_MAX_REQUESTS` | `500` | requests per worker |
| `PHP_FPM_REQUEST_TIMEOUT` | `0` | no limit |
| `PHP_MEMORY_LIMIT` | `128M` | memory_limit |
| `PHP_MAX_EXECUTION_TIME` | `30` | seconds |
| `PHP_ERROR_REPORTING` | `E_ALL` | ini syntax |
| `PHP_DISPLAY_ERRORS` | `Off` | `On` or `Off` |
| `PHP_OPCACHE_ENABLE` | `1` | `0` disables |
| `PHP_OPCACHE_VALIDATE_TIMESTAMPS` | `1` | `0` means never recheck files |
| `PHP_OPCACHE_REVALIDATE_FREQ` | `120` | seconds; `0` checks every request |
| `PHP_SESSION_SAVE_PATH` | work dir `sessions/` | sessions are lost on restart; use Redis or a volume path for durable sessions |
| `PHP_UPLOAD_TMP_DIR` | work dir `uploads/` | upload temp files |
| `ANGEL_PHP_WORKDIR` | see below | holds generated config, socket, temp files |

The environment reaches PHP workers (`clear_env` is off), so database URLs set on the service work with `getenv()`. Because of the 120 second default, code edits can take up to 2 minutes to appear until a redeploy or restart; set `PHP_OPCACHE_REVALIDATE_FREQ=0` while developing. PHP-FPM output and warnings go to service stdout. Traffic reaches the app over plain HTTP, so detect HTTPS with the `X-Forwarded-Proto` header:
```php
if (($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https') { $_SERVER['HTTPS'] = 'on'; }
```
The client IP is in `X-Forwarded-For`. Put database credentials in service environment variables (secret), and writable files on a volume. `/srv` is read-only, so framework caches must point to `/tmp` or a volume (for example Laravel `storage` and `bootstrap/cache`).
## Platform rules that apply to every code runtime

- Web service: set `type` to `web` and `port` (platform default for your own code is 3000). The platform exports `PORT` with that value. The process must listen on `0.0.0.0:$PORT`, never `127.0.0.1`. A `worker` has no port and no inbound traffic.
- `/srv` (the checked-out source plus build output) is read-only at run time. Install dependencies and generate assets in `build_script`, not at start. Persistent data goes on a volume mounted under `/srv/<mount path>` (create it with `volumes create`). `/tmp` and `/var/tmp` are scratch and vanish when the cell is replaced.
- A service with a volume runs exactly one cell and has a short interruption on each deploy. Without a volume, new cells start before old ones stop.
- `build_script` runs after checkout from the working directory (`root_dir`) with the service's environment. A failing command aborts the deploy and the previous release keeps running. Defaults: 5 minute limit and 1 GB disk outside `/srv` and the build cache. Never start daemons or watchers in the build; they are killed when it ends. `$ANGEL_BUILD_CACHE` is a directory that survives between builds for custom caches.
- `entrypoint` is the start command. It runs from the working directory and must stay in the foreground.
- Repository service: set `repo_url`, `ref`, optional `root_dir`, `build_script`, `entrypoint`. Private repositories use a Git secret (`git_secret`), never credentials in the URL. Code editor service: set `source_filename` (one filename, no directories) and `source_code` (single file, up to 512 KB). A service uses either a repository or the editor, never both.
- The runtime cannot be changed after creation. Environment variables: `services set-env` replaces the whole list, so send every variable to keep. Mark credentials `secret`, and use `"stage": "build"` for variables the build needs.
- Before creating, read `platform runtimes --runtime <slug> --format json` for the exact `example_*` fields and the smallest tier per model. Use the smallest tier unless the user asks otherwise. Then follow `service-create` and `service-deploy`.
- If `stay_current` is on, the service is rebuilt automatically when this runtime is upgraded, so builds must be reproducible.
