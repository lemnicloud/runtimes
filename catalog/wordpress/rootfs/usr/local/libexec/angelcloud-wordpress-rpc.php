<?php
require_once '/usr/local/share/angelcloud/wordpress/common.php';
// Raw WordPress/SQL output is never a management response.
ini_set('display_errors', '0');
putenv('WP_CLI_CACHE_DIR=/tmp/wordpress/wp-cli-cache');
function ac_run_wp($args, $input = '') {
    $command = array_merge(['/usr/local/bin/php','/usr/local/libexec/wp-cli.phar','--path='.AC_CORE,'--skip-plugins','--skip-themes','--no-color'], $args);
    $pipes = [];
    $p = proc_open($command, [0=>['pipe','r'],1=>['file','/dev/null','w'],2=>['file','/dev/null','w']], $pipes, AC_CORE);
    if (!is_resource($p)) { return false; }
    fwrite($pipes[0], $input); fclose($pipes[0]);
    return proc_close($p) === 0;
}
function ac_id($v) { return is_string($v) && preg_match('/^[1-9][0-9]{0,17}$/D', $v); }
function ac_roles($serialized) {
    $caps = @unserialize((string)$serialized, ['allowed_classes'=>false]); $roles=[];
    if (is_array($caps)) { foreach ($caps as $key=>$value) { if ($value === true && is_string($key)) { $roles[]=$key; } } }
    sort($roles); return implode(', ', $roles);
}
function ac_user_rows($db, $where='', $limit=1) {
    $p=ac_prefix();
    $rows=$db->query('SELECT u.ID,u.user_login,u.user_email,u.user_registered,COALESCE(m.meta_value,\'\') AS caps FROM `'.$p.'users` u LEFT JOIN `'.$p.'usermeta` m ON m.user_id=u.ID AND m.meta_key=\''.$p.'capabilities\' '.$where.' ORDER BY u.ID LIMIT '.(int)$limit)->fetch_all(MYSQLI_ASSOC);
    return $rows;
}
function ac_user_row($db, $u) {
    $id=(string)$u['ID']; $roles=ac_roles($u['caps']);
    $admin = strpos(', '.$roles.',', ', administrator,') !== false;
    $count=(int)$db->query('SELECT COUNT(*) FROM `'.ac_prefix().'usermeta` WHERE meta_key=\''.ac_prefix().'capabilities\' AND meta_value LIKE \'%"administrator";b:1%\'')->fetch_row()[0];
    $posts=(int)$db->query('SELECT COUNT(*) FROM `'.ac_prefix().'posts` WHERE post_author='.(int)$id)->fetch_row()[0];
    $reason=$admin && $count<=1 ? 'The last administrator is protected.' : ($posts ? 'Reassign this user’s content in WordPress before deleting the user.' : '');
    return ['id'=>$id,'revision'=>hash('sha256',json_encode([$id,$u['user_login'],$u['user_email'],$u['user_registered'],$roles])),'values'=>['username'=>$u['user_login'],'email'=>$u['user_email'],'role'=>$roles],'actions'=>['password.change'=>['available'=>true],'user.delete'=>['available'=>$reason==='','reason'=>$reason]]];
}
function ac_users($q) {
    if (ac_status()['state'] !== 'current') { return ac_failure('operation_unavailable','WordPress must be installed and its database current.'); }
    $db=ac_db(); $limit=isset($q['limit']) && $q['limit']>0 ? $q['limit'] : 50;
    $where=''; $direct=!empty($q['row_key']);
    if ($direct) { if (!ac_id($q['row_key'])) { return ac_failure('invalid_query','Invalid user selection.'); } $where='WHERE u.ID='.(int)$q['row_key']; $limit=1; }
    elseif (!empty($q['cursor'])) { if (!ac_id($q['cursor'])) { return ac_failure('invalid_query','Invalid page.'); } $where='WHERE u.ID>'.(int)$q['cursor']; }
    if (!is_int($limit) || $limit<1 || $limit>100) { return ac_failure('invalid_query','Invalid page size.'); }
    $rows=ac_user_rows($db,$where,$limit+($direct?0:1)); $more=count($rows)>$limit; if ($more) { array_pop($rows); }
    $result=['protocol'=>1,'rows'=>array_map(function($u)use($db){return ac_user_row($db,$u);},$rows)];
    if ($more) { $result['next_cursor']=(string)end($rows)['ID']; }
    return $result;
}
function ac_wp_load() {
    $_SERVER['HTTP_HOST']=parse_url(ac_url(), PHP_URL_HOST);
    $_SERVER['REQUEST_URI']=ac_sub_path().'/'; $_SERVER['HTTPS']='on'; $_SERVER['SERVER_PORT']='443';
    if (!defined('WP_USE_THEMES')) { define('WP_USE_THEMES', false); }
    require_once AC_CORE.'/wp-load.php';
    require_once AC_CORE.'/wp-admin/includes/user.php';
}
function ac_password($p) { return is_string($p) && strlen($p)>=8 && strlen($p)<=4096 && $p===trim($p) && !preg_match('/[\x00\r\n]/', $p); }
function ac_connect($v) {
    foreach (['database','database_name','database_user','database_password'] as $key) {
        if (!is_string($v[$key]??null) || $v[$key]==='' || strlen($v[$key])>4096 || strpos($v[$key],"\0")!==false) { return ac_failure('validation_failed','Choose MariaDB and enter the database name, username and password.'); }
    }
    $previous=ac_settings();
    $salts=$previous['salts']??[];
    $valid=is_array($salts);
    foreach (ac_salt_names() as $name) { if (!is_string($salts[$name]??null) || strlen($salts[$name])<32) { $valid=false; } }
    $candidate=['format'=>1,'table_prefix'=>$previous['table_prefix']??'wp_','salts'=>$valid?$salts:ac_new_salts()];
    foreach (['database','database_name','database_user','database_password'] as $key) { $candidate[$key]=$v[$key]; }
    if (!empty($previous['site_url'])) { $candidate['site_url']=$previous['site_url']; }
    $GLOBALS['ac_settings_override']=$candidate;
    try {
        try { ac_config(false); } catch (RuntimeException $e) { return ac_failure('validation_failed','Check the database connection.'); }
        for ($attempt=0;$attempt<5;$attempt++) {
            $status=ac_status();
            if ($status['state']!=='unreachable') { break; }
            if ($attempt<4) { sleep(1); }
        }
        if (!in_array($status['state'],['empty','current','upgrade','newer'],true)) { return ac_failure('connection_failed',$status['reason']); }
        ac_atomic_write(AC_SETTINGS,json_encode($candidate,JSON_THROW_ON_ERROR));
        ac_gate($status);
        return ['ok'=>true,'message'=>'Database connection saved.'];
    } finally { unset($GLOBALS['ac_settings_override']); }
}
function ac_bridge($method, $request) {
    if ($method==='status') { return ac_status(); }
    if ($method==='prepare') { return ac_prepare(); }
    if ($method==='gate') {
        $lock=ac_lock();
        $status=ac_status();
        ac_gate($status);
        return ['ok'=>true]+$status;
    }
    if ($method==='users') { return ac_users($request); }
    if ($method==='connection.read') { return ac_connection_read(); }
    if ($method==='installation.read') { return ac_address_read(); }
    if ($method==='settings.read') { if(ac_status()['state']!=='current'){return ac_failure('operation_unavailable','Install or upgrade WordPress first.');} $db=ac_db();return ['protocol'=>1,'values'=>['title'=>ac_option($db,'blogname'),'tagline'=>ac_option($db,'blogdescription')]+(array)ac_address_read()['values']]; }
    $lock=ac_lock(); $status=ac_status(); $v=$request['values']??[]; $context=$request['context']??[];
    if ($method==='site.configure') { return ac_connect($v); }
    if ($method==='site.install') {
        if (!is_string($v['title']??null) || trim($v['title'])==='' || !is_string($v['username']??null) || !preg_match('/^[a-zA-Z0-9_.@-]{1,60}$/D',$v['username']) || !filter_var($v['email']??'',FILTER_VALIDATE_EMAIL) || !ac_password($v['password']??null) || !ac_valid_url($v['site_url']??null)) {return ac_failure('validation_failed','Check the site title, public HTTPS address, administrator username, email and password.');}
        if ($status['state']==='current') {
            $db=ac_db();$q=$db->prepare('SELECT ID FROM `'.ac_prefix().'users` WHERE user_login=? AND user_email=?');$q->bind_param('ss',$v['username'],$v['email']);$q->execute();
            if($q->get_result()->num_rows===1 && ac_option($db,'blogname')===$v['title'] && rtrim((string)ac_option($db,'siteurl'),'/')===ac_url() && ac_origin()===rtrim($v['site_url'],'/')){return ['ok'=>true,'message'=>'WordPress is already installed.'];}
        }
        if ($status['state']!=='empty') {return ac_failure('installation_blocked',$status['reason']);}
        $settings=ac_settings(); $settings['site_url']=rtrim($v['site_url'],'/');
        ac_atomic_write(AC_SETTINGS,json_encode($settings,JSON_THROW_ON_ERROR));
        $GLOBALS['ac_settings_loaded']=$settings;
        $intent=['url'=>ac_url(),'title'=>$v['title'],'username'=>$v['username'],'email'=>$v['email']];
        ac_atomic_write(AC_CONTENT.'/.angelcloud-install.json',json_encode($intent));
        // WordPress browser authentication consumes slashed password input. The
        // pinned WP-CLI 2.12 core installer predates upstream core-command #311.
        // Apply the same escaping on stdin only; never place a password in argv.
        $ok=ac_run_wp(['core','install','--url='.ac_url(),'--title='.$v['title'],'--admin_user='.$v['username'],'--admin_email='.$v['email'],'--prompt=admin_password','--skip-email'],addslashes($v['password'])."\n");
        $after=ac_status(); ac_gate($after);
        if (!$ok || $after['state']!=='current') {return ac_failure('installation_incomplete','Installation did not complete. Preserve the database and inspect its state before retrying.');}
        return ['ok'=>true,'message'=>'WordPress installed.'];
    }
    if ($method==='database.upgrade') {
        if ($status['state']==='current') {ac_gate($status);return ['ok'=>true,'message'=>'The WordPress database is already current.'];}
        if ($status['state']!=='upgrade') {return ac_failure('operation_unavailable',$status['reason']);}
        ac_gate($status);$ok=ac_run_wp(['core','update-db']);$after=ac_status();ac_gate($after);
        if (!$ok || $after['state']!=='current') {return ac_failure('upgrade_incomplete','The database upgrade could not be confirmed. WordPress remains gated; inspect the database before retrying.');}
        return ['ok'=>true,'message'=>'WordPress database upgraded.'];
    }
    if ($status['state']!=='current') {return ac_failure('operation_unavailable',$status['reason']);}
    if ($method==='site.settings') {
        if (!is_string($v['title']??null)||trim($v['title'])===''||!is_string($v['tagline']??null)||!ac_valid_url($v['site_url']??null)) {return ac_failure('validation_failed','Check the site title, tagline and public HTTPS address.');}
        $settings=ac_settings(); $settings['site_url']=rtrim($v['site_url'],'/');
        $GLOBALS['ac_settings_override']=$settings;
        try {
            ac_wp_load();
            update_option('blogname',$v['title']);update_option('blogdescription',$v['tagline']);
            ac_atomic_write(AC_SETTINGS,json_encode($settings,JSON_THROW_ON_ERROR));
            $GLOBALS['ac_settings_loaded']=$settings;
            ac_gate(ac_status());
            return ['ok'=>true,'message'=>'Site settings saved.'];
        } finally { unset($GLOBALS['ac_settings_override']); }
    }
    ac_wp_load();
    if ($method==='user.create') {
        if (!is_string($v['username']??null)||!preg_match('/^[a-zA-Z0-9_.@-]{1,60}$/D',$v['username'])||!filter_var($v['email']??'',FILTER_VALIDATE_EMAIL)||!ac_password($v['password']??null)||!in_array($v['role']??'subscriber',['subscriber','contributor','author','editor','administrator'],true)) {return ac_failure('validation_failed','Check the username, email, password and role.');}
        $id=wp_insert_user(['user_login'=>$v['username'],'user_email'=>$v['email'],'user_pass'=>wp_slash($v['password']),'role'=>$v['role']??'subscriber']);
        if(is_wp_error($id)){return ac_failure('user_create_failed','The user could not be created. The username or email may already be in use.');}
        return ['ok'=>true,'message'=>'WordPress user created.'];
    }
    if (!in_array($method,['password.change','user.delete'],true)||!ac_id($context['row_key']??null)) {return ac_failure('invalid_context','Choose a user from the table.');}
    global $wpdb;
    $wpdb->query('START TRANSACTION');
    try {
        $wpdb->get_row($wpdb->prepare("SELECT ID FROM {$wpdb->users} WHERE ID=%d FOR UPDATE",(int)$context['row_key']));
        // Recheck public metadata immediately before the write, on this connection.
        $rows=ac_user_rows($wpdb->dbh,'WHERE u.ID='.(int)$context['row_key']);
        $row=$rows?ac_user_row($wpdb->dbh,$rows[0]):null;
        if (!$row || !hash_equals($row['revision'],(string)($context['row_revision']??'')) || $row['values']['username']!==($v['username']??null)) { $wpdb->query('ROLLBACK');return ac_failure('stale_row','The selected user changed. Refresh the table and reopen the action.'); }
        $id=(int)$row['id'];
        if ($method==='password.change') {
            if(!ac_password($v['password']??null)){$wpdb->query('ROLLBACK');return ac_failure('validation_failed','Use at least 8 characters without leading/trailing whitespace or line breaks.');}
            wp_set_password(wp_slash($v['password']),$id);
        } else {
            if (!$row['actions']['user.delete']['available']) {$wpdb->query('ROLLBACK');return ac_failure('protected_user',$row['actions']['user.delete']['reason']);}
            if (!wp_delete_user($id)) {$wpdb->query('ROLLBACK');return ac_failure('user_delete_failed','The selected user could not be deleted.');}
        }
        $wpdb->query('COMMIT');return ['ok'=>true,'message'=>$method==='password.change'?'Password changed.':'WordPress user deleted.'];
    } catch(Throwable $e){$wpdb->query('ROLLBACK');throw $e;}
}
if (PHP_SAPI!=='cli' || !function_exists('posix_geteuid') || posix_geteuid()!==1000) {exit(1);}
if (($argv[1]??'')==='subpath') {
    try { echo ac_sub_path(); }
    catch (RuntimeException $e) { fwrite(STDERR, $e->getMessage()."\n"); exit(1); }
    exit(0);
}
$initial=ob_get_level(); ob_start();
try {
    $body=stream_get_contents(STDIN,262145);if(strlen($body)>262144){throw new RuntimeException('invalid_request');}
    $request=$body===''?[]:json_decode($body,true,20,JSON_THROW_ON_ERROR);if(!is_array($request)){throw new RuntimeException('invalid_request');}
    $result=ac_bridge($argv[1]??'', $request);
} catch(Throwable $e) {
    $known=['busy'=>['busy','Another WordPress operation is active. Retry when it completes.'],'storage'=>['storage_unavailable','Attach a writable volume at wp-content and check its permissions.']];
    $failure=$known[$e->getMessage()]??['operation_failed','The WordPress operation could not complete. Check application state before retrying.'];
    $result=ac_failure($failure[0],$failure[1]);
}
while(ob_get_level()>$initial){ob_end_clean();}
echo json_encode($result,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),"\n";
exit(($argv[1]??'')==='prepare' && isset($result['ok']) && !$result['ok']?1:0);
