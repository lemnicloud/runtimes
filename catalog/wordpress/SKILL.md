---
name: use-runtime-wordpress
description: WordPress.
---

# WordPress runtime (application)

## What it is
- Ready-made application, WordPress core 7.1.5 on lighttpd and PHP 8.5 (FPM, same extensions as the PHP runtimes), with WP-CLI at `/usr/local/bin/wp`. Runs as UID 1000 (user `www-data`). Entrypoint `/usr/local/bin/angelcloud-wordpress`.
- **Public web service**, default port 8080. On-demand eligible. Not private. No repository, build script, or editor code.
- **Requirements** (declared by the runtime): a **private network** and a **MariaDB** service on that same network. There is no database server in this runtime; the `mariadb` runtime provides it. Put WordPress and MariaDB on the same network.
- **Volume** at mount path `wp-content` (`/srv/wp-content`) required: plugins, themes, uploads, languages, and a private file `/srv/wp-content/.angelcloud-wordpress.json` (database connection, canonical URL, stable keys and salts). Include it in backups together with the database. One cell only.
- Core files and `wp-config.php` are read-only, shipped with the runtime (`/usr/local/share/wordpress`). Core updates arrive with runtime upgrades, not through the dashboard; the built-in file editors are disabled. Plugins and themes install and update normally into `wp-content`. lighttpd ignores `.htaccess`; pretty permalinks and the REST API work without it.
- Environment (all optional, none required): `WORDPRESS_SUB_PATH` (default `/`; for example `/blog`, each segment letters, digits, hyphens, underscores, set before installing), `WORDPRESS_TABLE_PREFIX` (default `wp_`, set before installing), `WORDPRESS_MAX_UPLOAD_SIZE` (default `64M`, whole number with `M` or `G`, max `4G`, drives lighttpd request limit and PHP upload and post size). All PHP-FPM and OPcache variables of the `php-8` runtime work too (`PHP_MEMORY_LIMIT`, `PHP_FPM_PM_CONTROL`, and so on). No `.htaccess`.
- Docs: https://angelbase.ai.id/docs/applications/wordpress/

## Full setup sequence
Example names: MariaDB service `db` on network `backend`, WordPress service `blog`.
1. **MariaDB**: if none exists, create one (`use-runtime-mariadb` skill), deploy, run its `admin.password`. `network services backend --runtime mariadb` shows MariaDB services already on a network.
2. **Dedicated database user**: on MariaDB, create a user with a short name. Its same-named database is created too, and its password is generated and printed once. Keep the password for step 6. Do not use `root`.
```json
["action", "run", "db", "user.create", "--table", "users", "--username", "wp"]
```
3. **Create the service** on the same network with the smallest tier and attach the volume. Set `WORDPRESS_SUB_PATH`, `WORDPRESS_TABLE_PREFIX`, `WORDPRESS_MAX_UPLOAD_SIZE` now with `env set blog KEY=VALUE` if the user wants non-defaults.
```json
["service", "create", "blog", "--runtime", "wordpress", "--tier", "<smallest tier>", "--network", "backend"]
["volume", "create", "blog-content", "--service", "blog", "--mount", "wp-content", "--size", "<MB>"]
```
4. Deploy with `service deploy blog`. The service may stay `starting` and serve no HTTP until installation succeeds; actions are still reachable. Do not treat that as a failure.
5. `action list blog` shows the setup order: `site.configure`, `site.install`, `dashboard.open`. Check each with `action show blog <action>` before running it.
6. **`site.configure`** ("Connect database"):
```json
["action", "run", "blog", "site.configure", "--database", "db", "--database-name", "wp", "--database-user", "wp", "--database-password", "<saved password>"]
```
   `--database` takes the MariaDB service name, resolved to its private `host:port`, or a `host:port`. `--database-name` (max 64) and `--database-user` (max 80) are the values from step 2, and `--database-password` (max 1024, never generated) is the saved password. It tests the connection and database state before atomically saving, generates the eight WordPress keys and salts, and preserves the previous config on failure. Wrong credentials, a non-empty unrelated schema, or a partial install give a controlled error; it never creates users or databases itself.
7. **`site.install`** ("Install WordPress"):
```json
["action", "run", "blog", "site.install", "--title", "Blog", "--username", "admin", "--email", "<email>"]
```
   `--title` (max 160), `--username` (max 60), `--email` (max 100). `--site-url` (max 2048, HTTPS origin, no path) defaults to the service URL; pass it for a custom domain. The admin password (8 to 1024 characters, no leading or trailing whitespace or line breaks) is generated and printed once; show it to the user once. Quotes and backslashes in a chosen `--password` are fine. Installation skips emails.
8. **`dashboard.open`** ("Your WordPress dashboard") is instructions with link path `/wp-admin/`; there is nothing to run. Give the user `https://<host>/wp-admin/` (with the subpath if set), using the `url` from `service show blog`.
9. Done: the site is available and the user signs in at the normal login page.

If a setup step is skipped, the service keeps waiting and the site is unavailable until it is finished. `action run` follows each run; if it returns before the run finishes, run the `next` command it prints.

## Actions after setup
| Key | Where | Field flags | Notes |
| --- | --- | --- | --- |
| `site.configure` | Actions | as above | repoint to another database or update its password, no redeploy needed; `action show blog site.configure` shows current values, never the password |
| `site.install` | Actions | as above | unavailable once installed |
| `site.settings` | Actions | `--title`, `--tagline` (max 500), `--site-url` (defaults to the service URL) | changing the address does not rewrite links stored in content; keeps the connection and salts |
| `database.upgrade` | Actions | none | run when a runtime upgrade needs a schema upgrade; take a MariaDB backup and a content snapshot first. Until it succeeds the site serves a static 503 page. Safe to repeat, never downgrades |
| `user.create` | table `users` | `--username` (max 60), `--email` (max 100), `--password`, `--role` (`subscriber` default, `contributor`, `author`, `editor`, `administrator`) | |
| `password.change` | `users` row | `--password` | |
| `user.delete` | `users` row, **destructive** | none | protects the last administrator and accounts that own content (reassign content in WordPress first) |

Table `users` ("WordPress users"): columns `username`, `email`, `role`. List rows and their IDs with `action table blog users`.

## Running table actions
- Table actions take `--table`; row actions also take `--row` with the row ID. The row supplies `username`, so never pass it for a row action.
```json
["action", "run", "blog", "user.delete", "--table", "users", "--row", "<row id>", "--yes"]
```
- A password left out is generated and printed once. Show it to the user exactly once and never repeat it later; no action returns a stored password.
- Destructive actions need an explicit yes from the user first, then `--yes`.

## Troubleshooting
- Database will not connect: both services must share the private network, and name, user, password must match the MariaDB user. If the MariaDB service was renamed, moved, or changed port, run `site.configure` again with `--database` set to it.
- Login says cookies are blocked: confirm the public address in `site.settings` is the exact HTTPS origin people use.
- Mail (password resets) needs the site's own SMTP plugin; nothing is emailed on install.
- Backups: snapshot the `wp-content` volume and the MariaDB volume together (`snapshot create <volume> <name>`) and restore them together.
- WP-CLI works in Shell as `wp <command>`.
- Do not create or delete MariaDB objects to fix an install error; fix the credentials instead.
