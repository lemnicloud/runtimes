---
name: use_runtime_wordpress
description: Runtime guide for WordPress services: MariaDB and private network prerequisites, the exact post_install sequence (connect database, install, dashboard), user and site operations, wp-content volume, subpath and upload variables, and day-2 tasks. Load when creating, setting up, or operating a WordPress service.
---

# WordPress runtime (application)

## What it is
- Ready-made application, WordPress core 7.1.5 on lighttpd and PHP 8.5 (FPM, same extensions as the PHP runtimes), with WP-CLI at `/usr/local/bin/wp`. Runs as UID 1000 (user `www-data`). Entrypoint `/usr/local/bin/angelcloud-wordpress`.
- **Public web service**, default port 8080. On-demand eligible. Not private. No repository, build script, or editor code.
- **Requirements** (declared by the runtime): a **private network** and a **MariaDB** service on that same network. There is no database server in this runtime; the `mariadb` runtime provides it. Put WordPress and MariaDB on the same `network`.
- **Volume** at mount path `wp-content` (`/srv/wp-content`) required: plugins, themes, uploads, languages, and a private file `/srv/wp-content/.angelcloud-wordpress.json` (database connection, canonical URL, stable keys and salts). Include it in backups together with the database. One cell only.
- Core files and `wp-config.php` are read-only, shipped with the runtime (`/usr/local/share/wordpress`). Core updates arrive with runtime upgrades, not through the dashboard; the built-in file editors are disabled. Plugins and themes install and update normally into `wp-content`. lighttpd ignores `.htaccess`; pretty permalinks and the REST API work without it.
- Environment (all optional, none required): `WORDPRESS_SUB_PATH` (default `/`; for example `/blog`, each segment letters, digits, hyphens, underscores, set before installing), `WORDPRESS_TABLE_PREFIX` (default `wp_`, set before installing), `WORDPRESS_MAX_UPLOAD_SIZE` (default `64M`, whole number with `M` or `G`, max `4G`, drives lighttpd request limit and PHP upload and post size). All PHP-FPM and OPcache variables of the `php-8` runtime work too (`PHP_MEMORY_LIMIT`, `PHP_FPM_PM_CONTROL`, and so on). No `.htaccess`.
- Docs: https://angelbase.ai.id/docs/applications/wordpress/

## Full setup sequence
1. **MariaDB**: if none exists, create one (`use_runtime_mariadb` skill), deploy, run its `admin.password`.
2. Make sure a private network exists and MariaDB is on it (`networks list`).
3. **Dedicated database user**: on MariaDB run `user.create` as a header action on table `users` with `create_database: true`, a short username such as `wp` (database name equals the username), and a generated password. Keep the password for step 7. Do not use `root`.
4. **Create the service**: runtime `wordpress`, same `network`, volume at `wp-content`, smallest tier. Set `WORDPRESS_SUB_PATH`, `WORDPRESS_TABLE_PREFIX`, `WORDPRESS_MAX_UPLOAD_SIZE` now if the user wants non-defaults. No required environment variables.
5. Deploy (`service-deploy`). The service may stay `starting` and serve no HTTP until installation succeeds; operations are still reachable. Do not treat that as a failure.
6. `operations list <service>`: `post_install_operations` is, in order, `site.configure`, `site.install`, `dashboard.open`. Inspect before each step.
7. **`site.configure`** ("Connect database", `read: true`): fields
   - `database` (type `service`, runtime `mariadb`): send the `endpoint` (`host:port`, for example `<db service>.<network>.internal:3306`) from `namespaces service-options --network <network>`.
   - `database_name` (max 64), `database_user` (max 80): the values from step 3.
   - `database_password` (type `password`, max 1024): the saved password.
   It tests the connection and database state before atomically saving, generates the eight WordPress keys and salts, and preserves the previous config on failure. Wrong credentials, a non-empty unrelated schema, or a partial install give a controlled error; it never creates users or databases itself.
8. **`site.install`** ("Install WordPress", `read: true`): fields `title` (max 160), `site_url` (url, max 2048, HTTPS origin with no path, default `{url}`: replace `{url}` with the service's public HTTPS origin or the custom domain), `username` (max 60), `email` (max 100), `password` (generated, 8 to 1024 characters, no leading or trailing whitespace or line breaks). Quotes and backslashes in passwords are fine. Installation skips emails. Show the admin password to the user once.
9. **`dashboard.open`** ("Your WordPress dashboard") is a **message** (link path `/wp-admin/`): do not invoke. Give the user `https://<host>/wp-admin/` (with the subpath if set).
10. Done: the site is available and the user signs in at the normal login page.

If a setup step is skipped, the service keeps waiting and the site is unavailable until it is finished.

## Operations after setup
| Key | Kind | Fields | Notes |
| --- | --- | --- | --- |
| `site.configure` | visible, `read: true` | as above | repoint to another database or update its password, no redeploy needed; non-secret values are prefilled by `operations read`, the password never is |
| `site.install` | visible, `read: true` | as above | unavailable once installed |
| `site.settings` | visible, `read: true` | `title`, `tagline` (max 500), `site_url` (default `{url}`) | changing the address does not rewrite links stored in content; keeps the connection and salts |
| `database.upgrade` | visible, no fields (`values: {}`) | | run when a runtime upgrade needs a schema upgrade; take a MariaDB backup and a content snapshot first. Until it succeeds the site serves a static 503 page. Safe to repeat, never downgrades |
| `user.create` | hidden, table `users` header action | `username` (max 60), `email` (max 100), `password`, `role` (`subscriber` default, `contributor`, `author`, `editor`, `administrator`) | |
| `password.change` | hidden, `users` row action | `username` (bound), `password` | |
| `user.delete` | hidden, `users` row action, **destructive** | `username` (bound) | protects the last administrator and accounts that own content (reassign content in WordPress first) |

Table `users` ("WordPress users"): columns `username`, `email`, `role`.

## How the operations are invoked
Follow the `service-operations` skill for the mechanics (`operations list`, `inspect`, `read-table`, `invoke`, `operation-runs get`). Runtime-specific facts:
- Operations marked hidden are never invoked standalone. Run them as table actions: header action context is `{"table":"<table>","action":"<operation>"}`; row action context also needs `row_key` (the row `id`) and `row_revision` (the row `revision`) from `operations read-table`. Never send bound fields (see below) in `values`.
- A fresh `request_key` for each new attempt; reuse the key only to retry the same one.
- Passwords: use the generator-compatible alphabet `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_=+[]{}:,.?` (8 to 1024 characters, no NUL or line breaks, 20 characters recommended). Generate it yourself, show it to the user exactly once, send it in `values`, and never read it back or repeat it later. The form field clears afterwards and no operation returns a stored password.
- Destructive operations need an explicit yes from the user first.

## Troubleshooting
- Database will not connect: both services must share the private network, and name, user, password must match the MariaDB user. If the MariaDB service was renamed, moved, or changed port, reselect the endpoint in `site.configure`.
- Login says cookies are blocked: confirm the public address in `site.settings` is the exact HTTPS origin people use.
- Mail (password resets) needs the site's own SMTP plugin; nothing is emailed on install.
- Backups: snapshot the `wp-content` volume and the MariaDB volume together and restore them together.
- WP-CLI works in Shell as `wp <command>`.
- Do not create or delete MariaDB objects to fix an install error; fix the credentials instead.
