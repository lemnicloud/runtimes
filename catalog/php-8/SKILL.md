---
name: use-runtime-php-8
description: PHP on lighttpd, no .htaccess.
---

# PHP

Serves PHP 8.5 apps behind a built-in web server. Pick it for plain PHP and frameworks with a front controller, such as Laravel, Symfony, or Slim. It ignores `.htaccess`; for apps that depend on `.htaccess` rules, use `php-8-apache`.

## Prepare the project

- The server handles the port; the app needs no listening code.
- When the framework has a `public/` directory, serve only that directory (see below), so code and config stay private.
- When the document root has an `index.php`, every request that doesn't match a file goes to it, with the original path and query string. Routers work without rewrite rules.
- Composer isn't installed. Commit `vendor/`, or download Composer in the build: `--build "curl -fsSLo composer.phar https://getcomposer.org/download/latest-stable/composer.phar && php composer.phar install --no-dev --optimize-autoloader"`.
- Available extensions: bcmath, bz2, curl, exif, fileinfo, ftp, gd, gmp, imagick, intl, mbstring, mysqli, pcntl, pdo_mysql, pdo_pgsql, pgsql, posix, redis, soap, sockets, sodium, zip, zlib, APCu, and OPcache. Others can't be added.
- The app can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced. Point framework caches, compiled views, and logs at `/tmp` or a volume (for Laravel, `storage` and `bootstrap/cache`), and keep uploads on a volume. Prefer logging to stderr.
- Requests arrive over plain HTTP. Detect HTTPS from `X-Forwarded-Proto` and the client IP from `X-Forwarded-For`, or configure the framework to trust the proxy:

```php
if (($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https') { $_SERVER['HTTPS'] = 'on'; }
```

- Service variables reach PHP; read them with `getenv()`.
- The service redeploys on its own when the runtime is upgraded (Stay Current is on by default), so commit `composer.lock`.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "php-8"]
```

When `--start` is omitted, the repository root is served, even with `--root-dir`. For any other document root, pass the start command with a path relative to the working directory, such as `public`, or `.` for the `--root-dir` directory itself:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "php-8", "--tier", "<tier>", "--repo", "<url>", "--start", "angelbase-php-lighttpd public"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

For a single file in the Code editor, use `index.php`; the start command is filled in. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "php-8", "--tier", "<tier>", "--source-filename", "index.php", "--source-code", "<code>"]
```

## Everyday tasks

- Set credentials: `["env", "set", "web", "DB_PASSWORD=...", "--secret", "DB_PASSWORD"]`. The service redeploys with them.
- Keep uploads and files the app writes on a volume, at the absolute path `/srv/storage`:

```json
["--namespace", "<slug>", "volume", "create", "web-storage", "--service", "web", "--mount", "storage", "--size", "1024"]
```

- Keep sessions across restarts: set `PHP_SESSION_SAVE_PATH` to a writable directory on a volume, such as `/srv/storage/sessions`. With several cells, use the framework's Redis or database session driver instead.
- Tune PHP with variables, set with `env set`. The page in the runtime's `env_reference` lists them all, such as `PHP_FPM_PM_MIN_SPARE_SERVERS` and `PHP_FPM_PM_MAX_SPARE_SERVERS` for `dynamic`.

| Variable | Default |
| --- | --- |
| `PHP_MEMORY_LIMIT` | `128M` |
| `PHP_MAX_EXECUTION_TIME` | `30` (seconds) |
| `PHP_DISPLAY_ERRORS` | `Off` |
| `PHP_FPM_PM_CONTROL` | `ondemand` (or `static`, `dynamic`) |
| `PHP_FPM_PM_MAX_CHILDREN` | `5` |
| `PHP_FPM_REQUEST_TIMEOUT` | `0` (no limit) |
| `PHP_OPCACHE_ENABLE` | `1` |
| `PHP_OPCACHE_VALIDATE_TIMESTAMPS`, `PHP_OPCACHE_REVALIDATE_FREQ` | `1`, `120` (seconds) |

Memory limit, execution time, error display, and error reporting (`PHP_ERROR_REPORTING`) can only be changed with these variables; `ini_set` has no effect on them. The OPcache revalidation settings only matter for PHP files the app writes at run time; code changes arrive by deploy.

- Read logs with `service logs web`. PHP errors and warnings appear there.

## Troubleshooting

- 404 for every route except `/`: the document root has no `index.php`. Serve `public` with `--start "angelbase-php-lighttpd public"`.
- 403 for a URL containing `/.`, including `/.well-known/`: hidden paths are always refused. Use `php-8-apache` if the app must serve `/.well-known/`.
- 403 for `.inc`, `.phtml`, `.phar`, `.phps`, or `.php5`-style files: these are never served. Rename them to `.php` or keep them outside the document root.
- Rewrite rules in `.htaccess` are ignored: this runtime doesn't read `.htaccess`. Rely on the `index.php` fallback, or use `php-8-apache`.
- Users are logged out after a deploy or sleep: sessions are temporary by default. Set `PHP_SESSION_SAVE_PATH` as above.
- Empty `$_FILES` or `$_POST` for large uploads: the request exceeds PHP's upload limits (2 MB per file, 8 MB per request). Keep uploads within them.
