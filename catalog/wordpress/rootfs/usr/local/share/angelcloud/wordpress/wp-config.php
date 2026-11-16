<?php
require_once '/usr/local/share/angelcloud/wordpress/common.php';
ac_config();
define('DB_HOST', ac_env('WORDPRESS_DB_HOST'));
define('DB_NAME', ac_env('WORDPRESS_DB_NAME'));
define('DB_USER', ac_env('WORDPRESS_DB_USER'));
define('DB_PASSWORD', ac_env('WORDPRESS_DB_PASSWORD'));
define('DB_CHARSET', 'utf8mb4');
define('DB_COLLATE', '');
foreach (ac_salt_names() as $name) { define($name, ac_env('WORDPRESS_' . $name)); }
$table_prefix = ac_prefix();
define('WP_HOME', ac_url());
define('WP_SITEURL', ac_url());
define('FS_METHOD', 'direct');
define('DISALLOW_FILE_EDIT', true);
define('WP_AUTO_UPDATE_CORE', false);
define('WP_TEMP_DIR', '/tmp/wordpress');
define('FORCE_SSL_ADMIN', true);
// kproxy overwrites this header at the trusted public ingress.
if (isset($_SERVER['HTTP_X_FORWARDED_PROTO']) && $_SERVER['HTTP_X_FORWARDED_PROTO'] === 'https') { $_SERVER['HTTPS'] = 'on'; }
if (!defined('ABSPATH')) { define('ABSPATH', '/usr/local/share/wordpress/'); }
require_once ABSPATH . 'wp-settings.php';
