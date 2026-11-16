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
mail configuration; installation uses --skip-email, and angelcloud does not email
initial credentials.

## Files and persistence

| Path | Purpose |
| --- | --- |
| `/usr/local/share/wordpress` | Pinned, read-only core and wp-config.php; Apache DocumentRoot |
| `/usr/local/share/wordpress/wp-content` | Absolute symlink to `/srv/wp-content` |
| `/usr/local/share/wordpress-seed/wp-content/themes` | Read-only bundled default themes, outside DocumentRoot |
| `/srv/wp-content` | Persistent plugins, themes, media, languages and native extension update staging |
| `/srv/wp-content/.angelcloud-wordpress.json` | Private mode-0600 connection, canonical URL and stable keys/salts, written by the setup Action |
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
mode-0600 JSON to `.angelcloud-wordpress.json` on the content volume. Failed
connection checks preserve the previous working configuration. Non-secret inputs
are prefilled on later visits. No environment release or redeploy is needed.
The runtime keeps only its `WORDPRESS_TABLE_PREFIX=wp_` default environment setting.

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
is executed from the volume. Apache blocks direct requests for this hidden file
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

Template smoke tests run in a plain chroot without the cell's device mounts.
Apache's `httpd -v` initializes APR randomness and fails there when `/dev/random`
is absent. The build checks that `httpd` is executable; the runner's shared-library
scan checks its dependencies. Validate Apache configuration and HTTP behavior in
the running jail, where entropy devices are available.

The service-field foundation requires base-15-1-r6 built and ready. Automatic
`{url}` prefill additionally requires the updated backend, a rebuilt/restarted
runner and the updated frontend before applying/building the WordPress runtime
and redeploying it. The r6 base is unchanged; no new base revision is needed.
This change has not been synced to production.

Password integration reference: [upstream WP-CLI core installer escaping fix](https://github.com/wp-cli/core-command/pull/311).
