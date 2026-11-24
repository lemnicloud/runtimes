<?php
// Shared by CLI probes and the read-only WordPress configuration; no WordPress boot.
const AC_CORE = '/usr/local/share/wordpress';
const AC_CONTENT = '/srv/wp-content';
const AC_WORK = '/tmp/wordpress';
const AC_SETTINGS = AC_CONTENT.'/.angelcloud-wordpress.json';
function ac_salt_names() { return ['AUTH_KEY','SECURE_AUTH_KEY','LOGGED_IN_KEY','NONCE_KEY','AUTH_SALT','SECURE_AUTH_SALT','LOGGED_IN_SALT','NONCE_SALT']; }
function ac_legacy_settings() {
    // Preserve the short-lived environment-based adapter on its next redeploy.
    $keys=['database'=>'DB_HOST','database_name'=>'DB_NAME','database_user'=>'DB_USER','database_password'=>'DB_PASSWORD','site_url'=>'SITE_URL'];
    $settings=['format'=>1,'table_prefix'=>getenv('WORDPRESS_TABLE_PREFIX') ?: 'wp_','salts'=>[]];
    foreach ($keys as $name=>$env) { $value=getenv('WORDPRESS_'.$env); $settings[$name]=$value===false?'':$value; }
    foreach (ac_salt_names() as $name) { $settings['salts'][$name]=getenv('WORDPRESS_'.$name) ?: ''; }
    return $settings;
}
function ac_settings() {
    if (isset($GLOBALS['ac_settings_override'])) { return $GLOBALS['ac_settings_override']; }
    if (is_link(AC_SETTINGS)) { throw new RuntimeException('configuration'); }
    if (file_exists(AC_SETTINGS)) {
        if (!is_file(AC_SETTINGS) || (fileperms(AC_SETTINGS) & 0077)!==0) { throw new RuntimeException('configuration'); }
        $body=file_get_contents(AC_SETTINGS, false, null, 0, 16385);
        if (!is_string($body) || strlen($body)>16384) { throw new RuntimeException('configuration'); }
        $settings=json_decode($body,true);
        if (!is_array($settings) || ($settings['format']??null)!==1) { throw new RuntimeException('configuration'); }
        return $settings;
    }
    return ac_legacy_settings();
}
function ac_connection_read() {
    $settings=ac_settings(); $values=[];
    // Reads are partial prefills, not submitted forms. A required field with no
    // saved value must be absent rather than an invalid empty string.
    foreach (['database','database_name','database_user'] as $key) {
        $value=$settings[$key]??null;
        if (is_string($value) && $value!=='') { $values[$key]=$value; }
    }
    return ['protocol'=>1,'values'=>(object)$values];
}
function ac_address_read() {
    $settings=ac_settings(); $url=$settings['site_url']??null;
    return ['protocol'=>1,'values'=>(object)(is_string($url) && $url!=='' ? ['site_url'=>$url] : [])];
}
function ac_valid_url($url) {
    if (!is_string($url) || $url==='' || strlen($url)>2048 || preg_match('/[\x00-\x20\x7f]/',$url)) { return false; }
    $u=parse_url($url);
    return $u && ($u['scheme']??'')==='https' && !empty($u['host']) && !isset($u['user']) && !isset($u['pass']) && !isset($u['query']) && !isset($u['fragment']) && in_array($u['path']??'', ['', '/'], true);
}
function ac_value($key) {
    // One snapshot per PHP request, so an atomic connection edit cannot mix old
    // and new credentials across the constants loaded by wp-config.php.
    if (isset($GLOBALS['ac_settings_override'])) { return $GLOBALS['ac_settings_override'][$key]??''; }
    $GLOBALS['ac_settings_loaded']=$GLOBALS['ac_settings_loaded']??ac_settings();
    return $GLOBALS['ac_settings_loaded'][$key]??'';
}
function ac_prefix() {
    $p=ac_value('table_prefix');
    if (!is_string($p) || !preg_match('/^[a-zA-Z0-9_]{1,32}$/D', $p)) { throw new RuntimeException('configuration'); }
    return $p;
}
function ac_sub_path() {
    $path=getenv('WORDPRESS_SUB_PATH');
    if ($path===false || $path==='' || $path==='/') { return ''; }
    if (strlen($path)>128 || !preg_match('~^(?:/[a-zA-Z0-9_-]+)+/?$~D', $path)) {
        throw new RuntimeException('Invalid WORDPRESS_SUB_PATH. Use / or a path such as /blog.');
    }
    return rtrim($path, '/');
}
function ac_origin() { $url=ac_value('site_url'); return is_string($url) ? rtrim($url, '/') : ''; }
function ac_url() { $origin=ac_origin(); return $origin==='' ? '' : $origin.ac_sub_path(); }
function ac_database_endpoint() {
    $value=ac_value('database');
    if (!is_string($value) || !preg_match('/^(?:\[([^\]]+)\]|([a-zA-Z0-9.-]+)):([1-9][0-9]{0,4})$/D', $value, $m) || (int)$m[3]>65535) { throw new RuntimeException('configuration'); }
    if ($m[1]!=='' && !filter_var($m[1], FILTER_VALIDATE_IP, FILTER_FLAG_IPV6)) { throw new RuntimeException('configuration'); }
    return [$m[1]!=='' ? $m[1] : $m[2], (int)$m[3]];
}
function ac_config($require_url=true) {
    foreach (['database','database_name','database_user','database_password'] as $key) {
        $v=ac_value($key);
        if (!is_string($v) || $v==='' || strlen($v)>4096 || strpos($v,"\0")!==false) { throw new RuntimeException('configuration'); }
    }
    $salts=ac_value('salts');
    if (!is_array($salts)) { throw new RuntimeException('configuration'); }
    foreach (ac_salt_names() as $name) {
        $v=$salts[$name]??null;
        if (!is_string($v) || strlen($v)<32 || strlen($v)>256 || preg_match('/[\x00\r\n]/',$v)) { throw new RuntimeException('configuration'); }
    }
    if ($require_url && !ac_valid_url(ac_origin())) { throw new RuntimeException('configuration'); }
    ac_database_endpoint();
    ac_prefix();
}
function ac_parse_salts($body) {
    if (!is_string($body) || strlen($body)>8192) { return null; }
    // The official endpoint returns define statements. Parse data, never eval it.
    preg_match_all("~^define\\(\\s*'([A-Z_]+)'\\s*,\\s*'([^'\\r\\n]{64})'\\s*\\);\\s*$~m",$body,$matches,PREG_SET_ORDER);
    $salts=[];
    foreach ($matches as $m) { if (in_array($m[1],ac_salt_names(),true) && !isset($salts[$m[1]]) && !preg_match('/[\x00\\\\]/',$m[2])) { $salts[$m[1]]=$m[2]; } }
    return count($salts)===8 && count(array_unique($salts))===8 ? $salts : null;
}
function ac_new_salts($fetch=null) {
    $fetch=$fetch??function() {
        $context=stream_context_create(['http'=>['timeout'=>3,'follow_location'=>0],'ssl'=>['verify_peer'=>true,'verify_peer_name'=>true]]);
        return @file_get_contents('https://api.wordpress.org/secret-key/1.1/salt/',false,$context,0,8193);
    };
    try { $salts=ac_parse_salts($fetch()); } catch (Throwable $e) { $salts=null; }
    if ($salts!==null) { return $salts; }
    $salts=[];
    foreach (ac_salt_names() as $name) { $salts[$name]=bin2hex(random_bytes(32)); }
    return $salts;
}
function ac_db() {
    ac_config(false);
    [$host,$port]=ac_database_endpoint();
    mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
    $db=mysqli_init(); $db->options(MYSQLI_OPT_CONNECT_TIMEOUT,2);
    $db->real_connect($host,ac_value('database_user'),ac_value('database_password'),ac_value('database_name'),$port);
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
        ac_config(false); $version = ac_versions(); $db = ac_db();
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
        if ($state==='current' && !ac_valid_url(ac_origin())) { $reason='Open Site settings in Actions to set the public site address.'; }
        return $version+['state'=>$state,'reason'=>$reason,'site_configured'=>ac_valid_url(ac_origin())];
    } catch (Throwable $e) {
        return ['state'=>$e->getMessage()==='configuration'?'configuration':'unreachable','reason'=>$e->getMessage()==='configuration'?'Open Connect database in Actions to choose MariaDB and configure the connection.':'Could not connect to MariaDB. Check the service and update the connection in Actions.'];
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
    if ($status['state'] === 'current' && ac_valid_url(ac_origin())) {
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
    if (!file_exists(AC_SETTINGS)) {
        // Import complete legacy configuration once, without rotating its salts.
        try { ac_config(); ac_atomic_write(AC_SETTINGS,json_encode(ac_settings(),JSON_THROW_ON_ERROR)); }
        catch (RuntimeException $e) { if ($e->getMessage()!=='configuration') { throw $e; } }
    }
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
