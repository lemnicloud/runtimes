---
name: use-runtime-php-8-apache
description: PHP on Apache, with .htaccess.
---

# PHP (Apache)

Serves PHP 8.5 apps with Apache, reading each directory's `.htaccess`. Pick it for apps that ship `.htaccess` rewrite rules. When the app doesn't need `.htaccess`, `php-8` is simpler.

## Prepare the project

- The server handles the port; the app needs no listening code.
- When the framework has a `public/` directory, serve only that directory (see below), so code and config stay private.
- Routing comes from `.htaccess`. Without rewrite rules, only existing files are served. For a front controller, use the framework's own `.htaccess`, or add `FallbackResource /index.php`.
- `.htaccess` supports rewrites (`RewriteRule`), `Header`, `Expires`, compression, `Options`, `DirectoryIndex`, `FallbackResource`, `SetEnvIf`, and `Require all granted|denied`. These directives return 500: `php_value`, `php_flag`, `Order`, `Deny from`, `Allow from`, `Require ip`, and `AuthType Basic`. Wrap optional blocks in `<IfModule>`, or remove them.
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
["--namespace", "<slug>", "runtime", "show", "php-8-apache"]
```

When `--start` is omitted, the repository root is served, even with `--root-dir`. For any other document root, pass the start command with a path relative to the working directory, such as `public`, or `.` for the `--root-dir` directory itself:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "php-8-apache", "--tier", "<tier>", "--repo", "<url>", "--start", "angelbase-php-apache public"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

For a single file in the Code editor, use `index.php`; the start command is filled in. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "php-8-apache", "--tier", "<tier>", "--source-filename", "index.php", "--source-code", "<code>"]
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

Memory limit, execution time, error display, and error reporting (`PHP_ERROR_REPORTING`) can only be changed with these variables: `ini_set` has no effect on them, and `php_value` in `.htaccess` returns 500. The OPcache revalidation settings only matter for PHP files the app writes at run time; code changes arrive by deploy.

- Add Apache directives that `.htaccess` can't hold: commit a file with them and set `ANGEL_APACHE_INCLUDE` to its absolute path, such as `/srv/apache.conf`. A missing file is skipped silently.
- Read logs with `service logs web`. PHP errors and Apache errors appear there; there is no request log from Apache.

## Troubleshooting

- 500 on every request: `.htaccess` uses an unsupported directive, such as `php_value`, `Order`, `Require ip`, or `AuthType Basic`. The error appears in `service logs web`. Remove the directive or wrap it in `<IfModule>`.
- 404 for every route except `/`: there are no rewrite rules, or the wrong directory is served. Serve `public` with `--start "angelbase-php-apache public"` and add `FallbackResource /index.php` if the framework has no `.htaccess`.
- 403 for a URL containing `/.` (except `/.well-known/`), or for `.inc`, `.phtml`, `.phar`, `.phps`, or `.php5`-style files: these are never served. Keep such files outside the document root.
- Users are logged out after a deploy or sleep: sessions are temporary by default. Set `PHP_SESSION_SAVE_PATH` as above.
- Empty `$_FILES` or `$_POST` for large uploads: the request exceeds PHP's upload limits (2 MB per file, 8 MB per request). Keep uploads within them.
