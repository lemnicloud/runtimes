# WordPress

WordPress 7.1.4 on the complete PHP 8.5/Apache runtime, with WP-CLI 2.12.0 and r6.
The package list and `angelcloud-php-apache` launcher are copied from
[php-8-apache](../php-8-apache/README.md); the launcher is byte-for-byte unchanged.
All PHP/FPM, logging, environment and OPcache settings continue to apply, including
the default 120-second OPcache timestamp-check interval. WordPress adds its own
launcher, Apache include, core files/configuration and management RPC.

**There is no MariaDB/MySQL server in this image.** Connect a separate private
MariaDB service. Both applications and their RPCs run as UID 1000 in separate jails.

## Create a site

1. Set up MariaDB using its existing post-install administrator-password action.
2. In MariaDB Actions, create a dedicated user with **Create matching database**
   enabled. Save its password. The account uses host `%`, equivalent to `*`.
3. Create WordPress on the same private network. Attach a volume at `wp-content`.
4. Select MariaDB for WORDPRESS_DB_HOST. Manually enter the database name,
   username and secret password. Selection supplies only the private host/port.
5. Configure WORDPRESS_SITE_URL as the site's public HTTPS origin, without a
   subdirectory, query or fragment. Supply all eight stable secret keys/salts.
6. In the full-page post-install flow, enter the site title and WordPress
   administrator username/email/password, save the password, then Install WordPress.
7. Open the dashboard link and Continue to finish setup. The same actions remain
   available later in Actions.

A fresh service waits before opening HTTP until installation succeeds. Skipping
setup leaves it waiting. Wrong database credentials, an unrelated/nonempty
schema or partial installation produce controlled diagnostics. The adapter never
creates a database/user, calls MariaDB RPC or deletes existing database objects
to resolve an installation problem. Repeated requests retain operation idempotency;
installation additionally checks existing site/user metadata before accepting a
retry as already complete. Passwords may contain quotes/backslashes; the adapter applies WordPress’s native
password escaping for installation, user creation and changes. Leading/trailing
whitespace and line breaks are rejected. General WordPress email requires your own outbound
mail configuration; installation uses --skip-email, and angelcloud does not email
initial credentials.

## Files and persistence

| Path | Purpose |
| --- | --- |
| `/usr/local/share/wordpress` | Pinned, read-only core and wp-config.php; Apache DocumentRoot |
| `/usr/local/share/wordpress/wp-content` | Absolute symlink to `/srv/wp-content` |
| `/usr/local/share/wordpress-seed/wp-content/themes` | Read-only bundled default themes, outside DocumentRoot |
| `/srv/wp-content` | Persistent plugins, themes, media, languages and native extension update staging |
| `/tmp/wordpress` | Disposable, private runtime workspace and database-upgrade gate |
| `/tmp/wordpress/php-apache` | Original PHP/Apache supervisor workspace |

The runner verifies the backing dataset before mounting it. The launcher also
requires a writable, separate mounted content filesystem, refusing a plain absent
volume directory. Fresh theme seeding is locked and resumable, never overwrites
existing files, and does not restore removed defaults on subsequent starts.
Migrations with existing themes are preserved. Content is reused on every release.

The volume deliberately contains interpreted PHP plugins/themes while retaining
`noexec,nosuid`: native executables and management programs remain in the image.
Normal WordPress plugin/theme installs and updates stay under administrator
control. Core's own file updater is disabled; the built-in editors are disabled.
The complete content directory remains at WordPress's standard path.

Apache uses fixed permalink rules and AllowOverride None for both core and the
real content target. Plugin/theme PHP works; script requests under uploads,
private dotfiles, wp-config.php and native upgrade/rollback staging directories
are denied. Uploaded .htaccess files do not change server behavior.

## Configuration

| Variable | Meaning |
| --- | --- |
| `WORDPRESS_DB_HOST` | Required service selector, filtered to MariaDB on the same namespace/network; stores private host:port |
| `WORDPRESS_DB_NAME` | Database you created manually |
| `WORDPRESS_DB_USER` | Dedicated site user you created manually |
| `WORDPRESS_DB_PASSWORD` | Secret site database password |
| `WORDPRESS_SITE_URL` | Canonical public HTTPS origin; configures WP_HOME and WP_SITEURL |
| `WORDPRESS_TABLE_PREFIX` | Runtime-fixed `wp_` prefix |
| `WORDPRESS_AUTH_KEY`, `WORDPRESS_SECURE_AUTH_KEY`, `WORDPRESS_LOGGED_IN_KEY`, `WORDPRESS_NONCE_KEY` | Required stable secrets, at least 32 bytes each |
| `WORDPRESS_AUTH_SALT`, `WORDPRESS_SECURE_AUTH_SALT`, `WORDPRESS_LOGGED_IN_SALT`, `WORDPRESS_NONCE_SALT` | Required stable secrets, at least 32 bytes each |

Generate independent keys/salts with `openssl rand -hex 32`, store them as secrets
and retain them across releases. Their configuration is immutable after creation;
secret-rotation workflows are outside this first version. Database credentials
remain editable so you can rotate them manually alongside MariaDB.

The selector stores an address, without a persistent service-ID binding. Rename,
port or private-network changes require reselection and redeployment. It fetches
no credentials. Changes to the canonical site URL take effect through normal
configuration deployment; existing content links are not automatically rewritten.
Both the public proxy HTTPS header and WordPress's canonical HTTPS configuration
are respected; confirm custom domains and loopback/WP-Cron on the deployed ingress.

## Actions and core releases

- Install WordPress: post-install and Actions; disabled once installed.
- Open dashboard: message link to /wp-admin/, also a post-install step.
- Site settings: prefilled title and tagline; saves normal WordPress options.
- WordPress users: read-only username/email/role table with hidden create,
  password-change and delete forms. The final administrator is protected; users
  owning posts must have content reassigned through WordPress before deletion.
- Upgrade database: manual action with no input fields. Runs wp core update-db
  only for an older schema, then checks the resulting version. Repeated calls on
  a current database report success. A newer schema never gets downgraded.

Core files change through pinned runtime builds/deployments. When an installed
site needs a database upgrade, Apache serves a static HTTP 503 page until the
manual action succeeds. Its TCP listener lets the new release become current so
Actions can reach its new core version. Failed/unknown upgrades preserve data and
keep normal traffic gated. Fresh installation uses the existing starting-cell
RPC path. Validate promotion and persistent mounts on the real FreeBSD runner.

Plugin/theme updating, OPcache behavior, Stay Current and deployment rollback
retain their existing behavior. WordPress cannot create its native .maintenance
file beside read-only core; this feature adds no extension-update maintenance
workaround, proxy maintenance mode, automated snapshots, restore or rollback
controller. Reverting an image does not revert the database or content. Use
existing backup/restore tools manually and retain matching content/database
recovery points with the core version and configuration.

## Validation and rollout

```sh
python3 runtime.py validate catalog
python3 -m unittest -v test_service_field test_wordpress
# Opt-in real PHP 8.5/FPM, Apache, WordPress and separate MariaDB:
docker build -t angelcloud-wordpress-test:8.5 tests/wordpress
# Place the exact pinned archives from setup/000.sh in /tmp/angelcloud-wordpress-artifacts.
ANGELCLOUD_WORDPRESS_IMAGE=angelcloud-wordpress-test:8.5 python3 -m unittest -v test_wordpress
```

Native tests cover initial setup/manual credentials, unrelated data preservation,
user operations and last-admin protection, settings, read-only core, redeployment
preparation, schema upgrades, HTTP access rules, pretty permalinks, administrator
login, native FPM plugin/theme installs/updates, media thumbnails, OPcache
invalidation and plaintext absence from database query logs. Test-only fixture
bridges and MariaDB containers are not installed in the application image.
Linux integration does not replace FreeBSD nullfs/mount and deployment acceptance.

Template smoke tests run in a plain chroot without the cell's device mounts.
Apache's `httpd -v` initializes APR randomness and fails there when `/dev/random`
is absent. The build checks that `httpd` is executable; the runner's shared-library
scan checks its dependencies. Validate Apache configuration and HTTP behavior in
the running jail, where entropy devices are available.

Deploy the updated backend, **rebuild and restart the runner**, and deploy the
frontend before applying these runtime definitions. Apply/build base-15-1-r6
ready, then apply/build WordPress and deploy it. Existing PHP/MariaDB definitions
and r5 children remain unchanged. This change has not been synced to production.

Password integration reference: [upstream WP-CLI core installer escaping fix](https://github.com/wp-cli/core-command/pull/311).
