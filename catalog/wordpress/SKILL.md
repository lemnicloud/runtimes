---
name: use-runtime-wordpress
description: WordPress.
---

# WordPress

A website and blog platform. It runs as a public web service, keeps its database in a separate MariaDB service, and stores plugins, themes, and uploads on a volume.

## Before you start

- **Defaults:** a name from the request (here `blog`), the smallest tier from `runtime show wordpress`, a 2048 MB volume, and an existing MariaDB on a private network, or a new one named after the site (network `blog`, service `blog-db`) set up with the use-runtime-mariadb skill. `network services <network> --runtime mariadb` shows existing ones. The examples below use `db` and `blog`.
- **Ask once, up front,** for the site title, the admin username, and the admin email, unless the request gives them. For a technical user, add the defaults you'll use in the same message. Start the steps below while waiting; only step 4 needs the answers. If the user leaves them to you, use the email from `whoami`, its part before `@` as the username, and a title from the request.
- **A MariaDB user for WordPress.** This creates the user `wp` and a database of the same name. The password is printed once: keep it for step 3. The user doesn't need it.
```json
["--namespace", "<slug>", "action", "run", "db", "user.create", "--table", "users", "--username", "wp"]
```
- **Optional settings,** passed at create with `--env`:
  - `WORDPRESS_SUB_PATH`: serve under a path such as `/blog` (default `/`, at most 128 characters, letters, digits, `-` and `_` per segment). Set it before installing.
  - `WORDPRESS_TABLE_PREFIX`: default `wp_`. It is fixed when the database is connected, so set it before `site.configure`.
  - `WORDPRESS_MAX_UPLOAD_SIZE`: default `64M`. A number with `M` or `G`, or a bare number of MB, at most `4G`.

## Create and set up

1. Create the service on MariaDB's network and attach a volume. The volume also holds the site's private configuration, including the database connection.
```json
["--namespace", "<slug>", "service", "create", "blog", "--runtime", "wordpress", "--tier", "<tier>", "--network", "<network>"]
["--namespace", "<slug>", "volume", "create", "blog-content", "--service", "blog", "--size", "<MB>"]
```
2. Deploy. The service may stay starting and serve nothing until WordPress is installed; that is expected, and actions still work. If the deploy returns early, run the `next` command it prints.
```json
["--namespace", "<slug>", "service", "deploy", "blog"]
```
3. Connect the database. The action tests the connection before saving it.
```json
["--namespace", "<slug>", "action", "run", "blog", "site.configure", "--database", "db", "--database-name", "wp", "--database-user", "wp", "--database-password", "<saved password>"]
```
4. Install WordPress. Usernames use only letters, digits, and `_ . @ -`, up to 60 characters. The site address defaults to the service URL; for a custom domain pass `--site-url https://<hostname>` (no path, even with a sub path). The administrator password is printed once: show it to the user once.
```json
["--namespace", "<slug>", "action", "run", "blog", "site.install", "--title", "<site title>", "--username", "<admin username>", "--email", "<email>"]
```
5. The last step, `dashboard.open`, is instructions only. Nothing needs to be run or marked done. Tell the user the site address, the admin address `<url><sub path>/wp-admin/` (`url` from `service show blog`), the username, and the password. For a technical user, also name the database service, network, and volumes.
6. To remove the site, delete the WordPress service and its volume, and the MariaDB service, its volume, and the network if nothing else uses them. A clear request to remove the site is the confirmation; otherwise confirm once, calling it "the site and all its content". List what was removed only for a technical user.

## Everyday tasks

- **Title, tagline, address:** pass only what changes; the rest keeps its current value. A new address does not rewrite links in existing content.
```json
["--namespace", "<slug>", "action", "run", "blog", "site.settings", "--tagline", "<new tagline>"]
```
- **Users:** `action table blog users` lists row IDs, usernames, emails, and roles. Always pass `--role` when creating: `subscriber`, `contributor`, `author`, `editor`, or `administrator`. Passwords are generated and printed once; `--password` chooses one. Delete only after the user confirms; the last administrator and users who own content are protected.
```json
["--namespace", "<slug>", "action", "run", "blog", "user.create", "--table", "users", "--username", "<username>", "--email", "<email>", "--role", "editor"]
["--namespace", "<slug>", "action", "run", "blog", "password.change", "--table", "users", "--row", "<row id>"]
["--namespace", "<slug>", "action", "run", "blog", "user.delete", "--table", "users", "--row", "<row id>", "--yes"]
```
- **New database password or moved database:** run `site.configure` again; other fields keep their current values. No redeploy needed.
```json
["--namespace", "<slug>", "action", "run", "blog", "site.configure", "--database-password", "<new password>"]
```
- **Plugins and themes:** installed and updated in the dashboard. WordPress itself is updated by the platform, and the built-in file editors are off. `.htaccess` files are ignored.
- **After a platform update:** if the site shows a maintenance page and `action list blog` shows `database.upgrade` available, snapshot both volumes, then run it.
```json
["--namespace", "<slug>", "action", "run", "blog", "database.upgrade"]
```
- **Variables:** `env set` changes only the named variables; a running service redeploys. PHP settings such as `PHP_MEMORY_LIMIT` work.
- **Mail and WP-CLI:** mail needs an SMTP plugin. WP-CLI runs as `wp`, with `service exec blog -- "wp plugin list"`.

## Backups

Snapshot the content volume and the MariaDB volume together, and restore them together. To restore content, confirm with the user, restore into a new volume, detach the old one, and attach the new one; the service restarts by itself.
```json
["--namespace", "<slug>", "snapshot", "create", "blog-content", "<snapshot name>"]
["--namespace", "<slug>", "snapshot", "restore", "blog-content", "<snapshot name>", "--name", "blog-content-restored"]
["--namespace", "<slug>", "volume", "update", "blog-content", "--service", ""]
["--namespace", "<slug>", "volume", "update", "blog-content-restored", "--service", "blog", "--mount", "wp-content"]
```

## Troubleshooting

- **Site unavailable after deploy:** setup isn't finished. Only `site.configure` and `site.install` hold the site back; `action list blog` shows which is due.
- **Database won't connect:** both services must share the network, and the name, user, and password must match the MariaDB user. If MariaDB was renamed or moved, rerun `site.configure` with `--database`.
- **Install says the database isn't empty:** don't delete anything; ask the user. A new MariaDB user gives an empty database.
- **Actions ask for the public site address:** run `site.settings` with `--site-url`.
- **Login says cookies are blocked:** the site address must be the exact HTTPS address people use.
- **Uploads too large:** raise `WORDPRESS_MAX_UPLOAD_SIZE`.
- **Deploy fails on a `WORDPRESS_` variable:** fix its value with `env set`.
