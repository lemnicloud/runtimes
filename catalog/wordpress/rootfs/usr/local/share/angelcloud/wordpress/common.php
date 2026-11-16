<?php
// Shared by CLI probes and the read-only WordPress configuration; no WordPress boot.
const AC_CORE = '/usr/local/share/wordpress';
const AC_CONTENT = '/srv/wp-content';
const AC_WORK = '/tmp/wordpress';
function ac_env($key) { $v = getenv($key); return $v === false ? '' : $v; }
function ac_salt_names() { return ['AUTH_KEY','SECURE_AUTH_KEY','LOGGED_IN_KEY','NONCE_KEY','AUTH_SALT','SECURE_AUTH_SALT','LOGGED_IN_SALT','NONCE_SALT']; }
function ac_prefix() {
    $p = ac_env('WORDPRESS_TABLE_PREFIX') ?: 'wp_';
    if (!preg_match('/^[a-zA-Z0-9_]{1,32}$/D', $p)) { throw new RuntimeException('configuration'); }
    return $p;
}
function ac_url() { return rtrim(ac_env('WORDPRESS_SITE_URL'), '/'); }
function ac_config() {
    foreach (['WORDPRESS_DB_HOST','WORDPRESS_DB_NAME','WORDPRESS_DB_USER','WORDPRESS_DB_PASSWORD','WORDPRESS_SITE_URL'] as $key) {
        if (ac_env($key) === '' || strpos(ac_env($key), "\0") !== false) { throw new RuntimeException('configuration'); }
    }
    foreach (ac_salt_names() as $name) { if (strlen(ac_env('WORDPRESS_'.$name)) < 32) { throw new RuntimeException('configuration'); } }
    $u = parse_url(ac_url());
    if (!$u || ($u['scheme'] ?? '') !== 'https' || empty($u['host']) || isset($u['user']) || isset($u['pass']) || isset($u['query']) || isset($u['fragment']) || !in_array($u['path'] ?? '', ['', '/'], true)) { throw new RuntimeException('configuration'); }
    ac_prefix();
}
function ac_db() {
    ac_config();
    if (!preg_match('/^([a-zA-Z0-9.-]+):([1-9][0-9]{0,4})$/D', ac_env('WORDPRESS_DB_HOST'), $m) || (int)$m[2] > 65535) { throw new RuntimeException('configuration'); }
    mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
    $db = mysqli_init(); $db->options(MYSQLI_OPT_CONNECT_TIMEOUT, 2);
    $db->real_connect($m[1], ac_env('WORDPRESS_DB_USER'), ac_env('WORDPRESS_DB_PASSWORD'), ac_env('WORDPRESS_DB_NAME'), (int)$m[2]);
    $db->set_charset('utf8mb4');
    return $db;
}
function ac_versions() {
    require AC_CORE.'/wp-includes/version.php';
    return ['expected'=>(int)$wp_db_version, 'version'=>$wp_version];
}
function ac_option($db, $name) {
    $q = $db->prepare('SELECT option_value FROM `'.ac_prefix().'options` WHERE option_name=? LIMIT 1');
    $q->bind_param('s', $name); $q->execute(); $row = $q->get_result()->fetch_row();
    return $row ? $row[0] : null;
}
function ac_status() {
    try {
        ac_config(); $version = ac_versions(); $db = ac_db();
        $tables = array_column($db->query('SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()')->fetch_all(MYSQLI_ASSOC), 'TABLE_NAME');
        if (!$tables) { return $version+['state'=>'empty','reason'=>'Ready to install WordPress.']; }
        foreach (['commentmeta','comments','links','options','postmeta','posts','term_relationships','term_taxonomy','termmeta','terms','usermeta','users'] as $t) {
            if (!in_array(ac_prefix().$t, $tables, true)) { return $version+['state'=>'partial','reason'=>'The database is not an empty or complete WordPress installation. Preserve its data and inspect it before retrying.']; }
        }
        $schema = ac_option($db, 'db_version');
        if (!is_string($schema) || !ctype_digit($schema)) { return $version+['state'=>'partial','reason'=>'WordPress database setup is incomplete. Inspect the existing data before retrying.']; }
        if (!ac_option($db, 'siteurl') || !ac_option($db, 'home')) { return $version+['state'=>'partial','reason'=>'WordPress site settings are incomplete. Inspect the existing database before retrying.']; }
        // WP_HOME/WP_SITEURL intentionally let configuration change the canonical
        // origin without silently rewriting stored content or database settings.
        $state = (int)$schema === $version['expected'] ? 'current' : ((int)$schema < $version['expected'] ? 'upgrade' : 'newer');
        $reason = ['current'=>'WordPress is ready.','upgrade'=>'This WordPress release needs a database upgrade. Open Actions to upgrade it.','newer'=>'The database belongs to newer WordPress core. Deploy a compatible image; schema downgrades are not supported.'][$state];
        return $version+['state'=>$state,'reason'=>$reason];
    } catch (Throwable $e) {
        return ['state'=>$e->getMessage()==='configuration'?'configuration':'unreachable','reason'=>$e->getMessage()==='configuration'?'Check the database configuration, public HTTPS URL and all eight stable keys/salts.':'Could not connect to the configured database. Check MariaDB, network, database name, username and password.'];
    }
}
function ac_work() {
    if (!is_dir(AC_WORK) && !mkdir(AC_WORK, 0700, true)) { throw new RuntimeException('storage'); }
    if (is_link(AC_WORK) || !is_writable(AC_WORK)) { throw new RuntimeException('storage'); }
    chmod(AC_WORK, 0700);
}
function ac_atomic_write($path, $contents, $mode = 0600) {
    if (!is_string($contents)) { throw new RuntimeException('storage'); }
    $tmp = tempnam(dirname($path), '.angelcloud.');
    if ($tmp === false) { throw new RuntimeException('storage'); }
    if (file_put_contents($tmp, $contents) !== strlen($contents) || !chmod($tmp, $mode) || !rename($tmp, $path)) {
        if (is_file($tmp)) { unlink($tmp); }
        throw new RuntimeException('storage');
    }
}
function ac_gate($status) {
    ac_work();
    if ($status['state'] === 'current') {
        ac_atomic_write(AC_WORK.'/ready', "ready\n");
    } else { if (file_exists(AC_WORK.'/ready') && !unlink(AC_WORK.'/ready')) { throw new RuntimeException('storage'); } }
}
function ac_lock() {
    if (!is_dir(AC_CONTENT) || is_link(AC_CONTENT)) { throw new RuntimeException('storage'); }
    $f = fopen(AC_CONTENT.'/.angelcloud.lock', 'c');
    if (!$f || !flock($f, LOCK_EX | LOCK_NB)) { throw new RuntimeException('busy'); }
    return $f;
}
function ac_seed_copy($source, $destination) {
    if (is_link($source)) { return; }
    if (is_dir($source)) {
        if (!file_exists($destination) && !mkdir($destination, 0755)) { throw new RuntimeException('storage'); }
        if (!is_dir($destination) || is_link($destination)) { return; }
        foreach (new DirectoryIterator($source) as $item) { if (!$item->isDot()) { ac_seed_copy($item->getPathname(), $destination.'/'.$item->getFilename()); } }
    } elseif (!file_exists($destination) && !is_link($destination)) {
        ac_atomic_write($destination, file_get_contents($source), 0644);
    }
}
function ac_prepare() {
    $volume = @stat(AC_CONTENT); $parent = @stat('/srv');
    if (!$volume || !$parent || $volume['dev'] === $parent['dev'] || !is_dir(AC_CONTENT) || is_link(AC_CONTENT) || !is_writable(AC_CONTENT)) { throw new RuntimeException('storage'); }
    $lock = ac_lock(); ac_work();
    foreach (['plugins','themes','uploads','languages','mu-plugins'] as $d) {
        if (!is_dir(AC_CONTENT.'/'.$d) && !mkdir(AC_CONTENT.'/'.$d, 0755)) { throw new RuntimeException('storage'); }
        if (is_link(AC_CONTENT.'/'.$d)) { throw new RuntimeException('storage'); }
    }
    $marker = AC_CONTENT.'/.angelcloud-seeded';
    if (!is_file($marker)) {
        // Existing themes/migrations are preserved. Complete an interrupted fresh seed.
        $themes = array_diff(scandir(AC_CONTENT.'/themes'), ['.','..','index.php']);
        $progress = AC_CONTENT.'/.angelcloud-seeding';
        if (!$themes || is_file($progress)) {
            ac_atomic_write($progress, "seeding\n");
            ac_seed_copy('/usr/local/share/wordpress-seed/wp-content/themes', AC_CONTENT.'/themes');
        }
        ac_atomic_write($marker, "seeded\n");
        if (is_file($progress)) { unlink($progress); }
    }
    ac_gate(ac_status());
    return ['ok'=>true];
}
function ac_failure($code, $message) { return ['ok'=>false,'code'=>$code,'message'=>$message]; }
