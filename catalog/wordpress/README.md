# WordPress

The pinned WordPress core release on lighttpd and PHP 8.5/FPM, with the latest stable WP-CLI.
lighttpd serves static files and passes PHP requests to a private PHP-FPM socket.
The runtime uses the same PHP extensions, PHP-FPM environment settings,
default `ondemand` worker mode, and 120-second OPcache timestamp-check interval as
[PHP (lighttpd)](../php-8/README.md) and [PHP (Apache)](../php-8-apache/README.md).

**There is no MariaDB/MySQL server in this image.** Connect a separate private
MariaDB service. Both applications and their RPCs run as UID 1000 in separate jails.

## Create a site

1. Set up MariaDB using its existing post-install administrator-password action.
2. In MariaDB Actions, create a dedicated user with **Create matching database**
   enabled. Save its password. The account uses host `%`, equivalent to `*`.
3. Create WordPress on the same private network. Attach a volume at `wp-content`.
4. Deploy without any required WordPress environment variables.
5. In **Connect database**, select MariaDB and enter the database name, username
   and saved database password. The selector supplies only the private host/port.
   The action checks the connection before saving it.
6. In **Install WordPress**, enter the site title, public HTTPS address and
   administrator username/email/password. The address is prefilled using `{url}`;
   edit it for a custom domain. Save the password, then Install WordPress.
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
mail configuration; installation uses --skip-email, and angelbase does not email
initial credentials.

## Files and persistence

| Path | Purpose |
| --- | --- |
| `/usr/local/share/wordpress` | Pinned, read-only core and wp-config.php; lighttpd document root |
| `/usr/local/share/wordpress/wp-content` | Absolute symlink to `/srv/wp-content` |
| `/usr/local/share/wordpress-seed/wp-content/themes` | Read-only bundled default themes, outside DocumentRoot |
| `/srv/wp-content` | Persistent plugins, themes, media, languages and native extension update staging |
| `/srv/wp-content/.angelbase-wordpress.json` | Private mode-0600 connection, canonical URL and stable keys/salts, written by the setup Action |
| `/tmp/wordpress` | Disposable, private runtime workspace and database-upgrade gate |
| `/tmp/wordpress/web` | lighttpd and PHP-FPM configuration, socket, and temporary files |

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

The image implements WordPress permalink routing and [hardening](https://developer.wordpress.org/advanced-administration/security/hardening/)
using lighttpd and its Lua request handler. Pretty permalinks and REST routes go
through the WordPress front controller with the original query string. Direct requests for
`wp-config.php`, dotfiles, include-only core paths, PHP-like files under uploads,
and upgrade staging directories are blocked. Plugins and themes can still serve
PHP from their own directories. lighttpd ignores `.htaccess` files, so a plugin that
depends on Apache directives needs equivalent lighttpd configuration.

## Configuration through Actions

**Connect database** (`site.configure`) is a post-install step and remains
available in Actions for later database connection/password changes:

| Input | Meaning |
| --- | --- |
| MariaDB service | Service selector filtered to MariaDB on the same namespace/network; stores private host:port |
| Database name | Database you created manually in MariaDB Actions |
| Database username | Dedicated site user you created manually |
| Database password | Existing site database password; never prefilled or returned |

The action validates connectivity and database state before atomically saving
mode-0600 JSON to `.angelbase-wordpress.json` on the content volume. Failed
connection checks preserve the previous working configuration. Non-secret inputs
are prefilled on later visits. No environment release or redeploy is needed.
The runtime defaults to `WORDPRESS_TABLE_PREFIX=wp_` and `WORDPRESS_SUB_PATH=/`.

Use `WORDPRESS_SUB_PATH=/blog` to serve the site, WordPress dashboard, and
assets under `/blog/`. lighttpd redirects the host root to the configured path.
The public address fields still store the HTTPS origin. The runtime appends the
validated subpath to both WordPress URLs and includes it in the dashboard link.
Changing the subpath may require updating absolute URLs stored in site content.

`WORDPRESS_MAX_UPLOAD_SIZE` (default `64M`, `M` or `G` suffix, at most `4G`) sets
lighttpd `server.max-request-size` and PHP `upload_max_filesize` and
`post_max_size` together. lighttpd streams request bodies to PHP-FPM
(`server.stream-request-body = 2`) instead of buffering them first.

The public site address belongs to **Site settings**, alongside the title and
tagline. The install form collects it initially with a `{url}` default; later
Site settings reads and updates the saved address without asking for MariaDB
credentials again. Changes preserve the database connection and stable salts.
Database connection edits retain the saved public address. Invalid address
submissions leave the saved configuration untouched. An existing current database
with no saved address stays gated until the address is set in Site settings.

On first successful setup, generate all eight keys/salts using the
[official WordPress secret-key service](https://api.wordpress.org/secret-key/1.1/salt/).
Parse the returned definitions as data; never evaluate remote PHP. A failed,
malformed or unavailable response falls back to independent cryptographically
random 64-character values generated locally. Discovery, reads and restarts do
not generate secrets. Connection edits preserve existing keys/salts and sessions.
Complete legacy environment-based configuration is imported on first preparation,
without rotating its existing salts; the saved file takes precedence afterward.

The read-only image's `wp-config.php` reads this JSON as data; no PHP configuration
is executed from the volume. lighttpd blocks direct requests for this hidden file
and the temporary hidden files used for atomic writes. Include it in the content
backup set alongside the matching database backup; it contains private secrets.

The selector stores an address, without a persistent service-ID binding. Rename,
port or private-network changes require reselection in Actions. It fetches no
credentials. Changing the canonical URL does not rewrite stored content links.
Both the public proxy HTTPS header and WordPress's canonical HTTPS configuration
are respected; confirm custom domains and loopback/WP-Cron on the deployed ingress.

## Actions and core releases

- Connect database: post-install and Actions; prefilled database connection,
  with a blank password field. Validates before replacing saved configuration.
- Install WordPress: post-install and Actions; title, public address and initial
  administrator details; disabled once installed.
- Open dashboard: message link to /wp-admin/, also a post-install step.
- Site settings: prefilled title, tagline and public address. Saves normal
  WordPress title/tagline options and the persistent canonical address.
- WordPress users: read-only username/email/role table with hidden create,
  password-change and delete forms. The final administrator is protected; users
  owning posts must have content reassigned through WordPress before deletion.
- Upgrade database: manual action with no input fields. Runs wp core update-db
  only for an older schema, then checks the resulting version. Repeated calls on
  a current database report success. A newer schema never gets downgraded.

Core files change through pinned runtime builds/deployments. When an installed
site needs a database upgrade, lighttpd serves a static HTTP 503 page until the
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
python3 -m unittest -v tests.test_service_field tests.test_wordpress
# Opt-in real PHP 8.5/FPM, lighttpd, WordPress and separate MariaDB:
docker build -t angelbase-wordpress-test:lighttpd tests/wordpress
# Place wordpress-7.1.5.tar.gz and wp-cli-2.12.0.phar (the test fixtures) in /tmp/angelbase-wordpress-artifacts.
ANGELBASE_WORDPRESS_IMAGE=angelbase-wordpress-test:lighttpd python3 -m unittest -v tests.test_wordpress
```

Native tests cover setup without required environment variables, manual credentials,
stable generated salts and private configuration, unrelated data preservation,
user operations and last-admin protection, settings, read-only core, redeployment
preparation, schema upgrades, HTTP access rules, pretty permalinks, administrator
login, native FPM plugin/theme installs/updates, media thumbnails, OPcache
invalidation and plaintext absence from database query logs. Test-only fixture
bridges and MariaDB containers are not installed in the application image.
Linux integration does not replace FreeBSD nullfs/mount and deployment acceptance.

Login checks use a verified test TLS endpoint and a real cookie jar: the browser
must receive WordPress's Secure test cookie on GET and return it on POST. Tests
never synthesize that cookie. If login reports blocked cookies while the public
origin and cookie path are correct, verify the edge coalesces split request
Cookie headers before forwarding to PHP. See [kproxy's protocol contract](../../../docs/kproxy.md#routing-and-protocols).

Template smoke tests check the lighttpd binary and package configuration files.
The launcher runs `lighttpd -tt` against its generated configuration before starting
PHP-FPM and lighttpd as UID 1000 in the jail.

The service-field foundation requires base-15-1-r9 built and ready. Automatic
`{url}` prefill additionally requires the updated backend, a rebuilt/restarted
runner and the updated frontend before applying/building the WordPress runtime
and redeploying it. No other base change is needed.

Password integration reference: [upstream WP-CLI core installer escaping fix](https://github.com/wp-cli/core-command/pull/311).
