"""WordPress catalog contracts and opt-in real PHP/Apache/MariaDB lifecycle."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
import base64
import hashlib
import io
import zipfile
import urllib.parse

ROOT=Path(__file__).resolve().parent
TREE=ROOT/'catalog/wordpress'
IMAGE=os.environ.get('ANGELCLOUD_WORDPRESS_IMAGE')
ARTIFACTS=Path(os.environ.get('ANGELCLOUD_WORDPRESS_ARTIFACTS','/tmp/angelcloud-wordpress-artifacts'))
PASSWORD="test-only '\" \\ $() admin12!"
DB_PASSWORD='test-only database12!'

class WordPressManifestTest(unittest.TestCase):
    def test_complete_php_copy_and_isolated_database(self):
        php=json.loads((ROOT/'catalog/php-8-apache/runtime.json').read_text())
        wp=json.loads((TREE/'runtime.json').read_text())
        self.assertEqual((ROOT/'catalog/php-8-apache/rootfs/usr/local/bin/angelcloud-php-apache').read_bytes(),(TREE/'rootfs/usr/local/bin/angelcloud-php-apache').read_bytes())
        self.assertTrue(set(php['runtime']['packages'])<=set(wp['runtime']['packages']))
        self.assertFalse(any('server' in package and ('mariadb' in package or 'mysql' in package) for package in wp['runtime']['packages']))
        self.assertEqual(wp['runtime']['parent'],'base-15-1-r6')
        self.assertEqual(wp['runtime']['required_mount_path'],'wp-content')
        self.assertEqual(wp['runtime']['required_envs']['WORDPRESS_DB_HOST']['type'],'service')
        self.assertEqual(wp['runtime']['required_envs']['WORDPRESS_DB_HOST']['runtime'],'mariadb')
        self.assertTrue(wp['runtime']['required_envs']['WORDPRESS_DB_PASSWORD']['secret'])
        d=json.loads((TREE/'rootfs/usr/local/share/angelcloud/wordpress/descriptor.json').read_text())
        self.assertEqual(d['operations']['database.upgrade']['fields'],{})
        self.assertNotIn('post_install',d['operations']['database.upgrade'])
        self.assertTrue(d['operations']['site.install']['post_install'])
        self.assertEqual(d['operations']['dashboard.open']['link']['path'],'/wp-admin/')
        for key in ['user.create','password.change','user.delete']:self.assertTrue(d['operations'][key]['hidden'])
        config=(TREE/'rootfs/usr/local/share/angelcloud/wordpress/wp-config.php').read_text()
        self.assertNotIn('AUTOMATIC_UPDATER_DISABLED',config)
        self.assertNotIn('DISALLOW_FILE_MODS',config)

@unittest.skipUnless(IMAGE and shutil.which('docker'),'Set ANGELCLOUD_WORDPRESS_IMAGE for native checks')
class WordPressLifecycleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name,digest in [('wordpress-7.1.4.tar.gz','881e53a4681ff2cd911651b11cccdede5ae477ddf0765af5d6a1a8b219a1d835'),('wp-cli-2.12.0.phar','ce34ddd838f7351d6759068d09793f26755463b4a4610a5a5c0a97b68220d85c')]:
            if hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()!=digest:raise AssertionError('Unexpected pinned artifact '+name)
        cls.network='ac-wordpress-'+uuid.uuid4().hex[:12]
        subprocess.run(['docker','network','create',cls.network],check=True,capture_output=True)
        cls.addClassCleanup(subprocess.run,['docker','network','rm',cls.network],capture_output=True)
        cls.db=subprocess.check_output(['docker','run','-d','--rm','--network',cls.network,'--network-alias','mariadb.default.internal','--tmpfs','/var/lib/mysql','-e','MARIADB_ROOT_PASSWORD=test-only-root','-e','MARIADB_DATABASE=wordpress','-e','MARIADB_USER=wordpress','-e','MARIADB_PASSWORD='+DB_PASSWORD,'mariadb:11.8'],text=True).strip()
        cls.addClassCleanup(subprocess.run,['docker','rm','-f',cls.db],capture_output=True)
        for _ in range(150):
            if cls.sql('SELECT 1',check=False).returncode==0:break
            time.sleep(.2)
        else:raise AssertionError('MariaDB fixture did not start')
        env={'WORDPRESS_DB_HOST':'mariadb.default.internal:3306','WORDPRESS_DB_NAME':'wordpress','WORDPRESS_DB_USER':'wordpress','WORDPRESS_DB_PASSWORD':DB_PASSWORD,'WORDPRESS_SITE_URL':'https://wordpress.example.test','PORT':'8080','ANGEL_HTTPD':'/usr/sbin/apache2','ANGEL_APACHE_MODDIR':'/usr/lib/apache2/modules','ANGEL_APACHE_SERVERROOT':'/etc/apache2'}
        for key in ['AUTH_KEY','SECURE_AUTH_KEY','LOGGED_IN_KEY','NONCE_KEY','AUTH_SALT','SECURE_AUTH_SALT','LOGGED_IN_SALT','NONCE_SALT']:env['WORDPRESS_'+key]='test-only-stable-'+key+'x'*40
        args=['docker','run','-d','--rm','--network',cls.network,'--entrypoint','sleep','--tmpfs','/srv/wp-content:uid=1000,gid=1000,mode=0755','--tmpfs','/tmp:mode=1777','-v',f'{ROOT}:/angel-src:ro','-v',f'{ARTIFACTS}:/angel-artifacts:ro']
        for key,value in env.items():args+=['-e',key+'='+value]
        cls.container=subprocess.check_output(args+[IMAGE,'infinity'],text=True).strip()
        cls.addClassCleanup(subprocess.run,['docker','rm','-f',cls.container],capture_output=True)
        cls.exec_cmd(['sh','-c',"mkdir -p /usr/local/share/angelcloud /usr/local/share/wordpress-seed /usr/local/libexec; ln -s /angel-src/catalog/base-15-1-r6/rootfs/usr/local/share/angelcloud/lua /usr/local/share/angelcloud/lua; ln -s /angel-src/catalog/wordpress/rootfs/usr/local/share/angelcloud/wordpress /usr/local/share/angelcloud/wordpress; tar -xzf /angel-artifacts/wordpress-7.1.4.tar.gz -C /usr/local/share; mv /usr/local/share/wordpress/wp-content /usr/local/share/wordpress-seed/; ln -s /srv/wp-content /usr/local/share/wordpress/wp-content; cp /angel-src/catalog/wordpress/rootfs/usr/local/share/angelcloud/wordpress/wp-config.php /usr/local/share/wordpress/wp-config.php; ln -s /angel-artifacts/wp-cli-2.12.0.phar /usr/local/libexec/wp-cli.phar; ln -s /angel-src/catalog/wordpress/rootfs/usr/local/libexec/angelcloud-wordpress-rpc.php /usr/local/libexec/angelcloud-wordpress-rpc.php; cp /angel-src/catalog/wordpress/rootfs/usr/local/bin/angelcloud-php-apache /usr/local/bin/angelcloud-php-apache; chmod 755 /usr/local/bin/angelcloud-php-apache; chmod 755 /usr/local/share/wordpress; ln -s /etc/mime.types /etc/apache2/mime.types"],root=True,timeout=40)
        cls.exec_cmd(['lua5.4','-e','require("posix.unistd")'])
        cls.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','prepare'])

    @classmethod
    def exec_cmd(cls,args,body=None,root=False,check=True,timeout=30):
        result=subprocess.run(['docker','exec','-i','-u','0' if root else '1000',cls.container]+args,input=body,text=True,capture_output=True,timeout=timeout)
        if check and result.returncode:raise AssertionError(result.stderr+result.stdout)
        return result
    @classmethod
    def sql(cls,query,check=True):
        result=subprocess.run(['docker','exec','-i',cls.db,'sh','-c','export MYSQL_PWD="$MARIADB_ROOT_PASSWORD"; exec mariadb --no-defaults -uroot --batch --raw --skip-column-names wordpress'],input=query,text=True,capture_output=True,timeout=20)
        if check and result.returncode:raise AssertionError(result.stderr)
        return result
    def rpc(self,method,request=None):
        code='arg={'+json.dumps(method)+'};dofile("/angel-src/catalog/wordpress/rootfs/usr/local/libexec/angelcloud-svc-rpc")'
        r=self.exec_cmd(['env','LUA_PATH=/usr/local/share/angelcloud/lua/?.lua;;','lua5.4','-e',code],body=json.dumps(request or {}),check=False,timeout=90)
        self.assertNotIn(PASSWORD,r.stdout+r.stderr);self.assertNotIn(DB_PASSWORD,r.stdout+r.stderr)
        try:return json.loads(r.stdout.splitlines()[-1])
        except (ValueError,IndexError):self.fail(r.stdout+r.stderr)
    def invoke(self,op,values=None,row=None):
        request={'protocol':1,'operation':op,'values':values or {}}
        if op in ['user.create','password.change','user.delete']:
            request['context']={'table':'users','action':op}
            if row:request['context'].update(row_key=row['id'],row_revision=row['revision'])
        return self.rpc('invoke',request)
    def users(self,query=None):return self.rpc('read',{'protocol':1,'table':'users','query':query or {}})
    def find(self,name):
        page=self.users({'limit':100});self.assertIn('rows',page)
        return next(row for row in page['rows'] if row['values']['username']==name)

    def extension_and_media_checks(self):
        # Fixture-only HTTP bridge exercises the same FPM filesystem/upgrader APIs
        # as wp-admin. It is never installed by the runtime manifest.
        bridge = r"""<?php
require '/usr/local/share/wordpress/wp-load.php';
require_once ABSPATH.'wp-admin/includes/file.php';
require_once ABSPATH.'wp-admin/includes/plugin.php';
require_once ABSPATH.'wp-admin/includes/theme.php';
require_once ABSPATH.'wp-admin/includes/class-wp-upgrader.php';
require_once ABSPATH.'wp-admin/includes/image.php';
require_once ABSPATH.'wp-admin/includes/media.php';
wp_set_current_user(1);
ob_start();
try {
    $action=$_GET['action'];$r=true;$extra=[];
    if($action==='plugin.install'){$r=(new Plugin_Upgrader(new Automatic_Upgrader_Skin()))->install('/tmp/ac-plugin-1.zip');if(!is_wp_error($r)&&$r){$r=activate_plugin('ac-fixture/ac-fixture.php');}}
    elseif($action==='plugin.upgrade'){
        $updates=get_site_transient('update_plugins');if(!is_object($updates)){$updates=new stdClass();}$updates->response=['ac-fixture/ac-fixture.php'=>(object)['slug'=>'ac-fixture','plugin'=>'ac-fixture/ac-fixture.php','new_version'=>'2.0','package'=>'/tmp/ac-plugin-2.zip','url'=>'https://example.test']];set_site_transient('update_plugins',$updates);
        $results=(new Plugin_Upgrader(new Automatic_Upgrader_Skin()))->bulk_upgrade(['ac-fixture/ac-fixture.php']);$r=is_array($results)?($results['ac-fixture/ac-fixture.php']??false):$results;
    }
    elseif($action==='plugin.version'){$extra=['version'=>function_exists('ac_fixture_version')?ac_fixture_version():null];}
    elseif($action==='theme.install'){$r=(new Theme_Upgrader(new Automatic_Upgrader_Skin()))->install('/tmp/ac-theme-1.zip');}
    elseif($action==='theme.upgrade'){
        $updates=get_site_transient('update_themes');if(!is_object($updates)){$updates=new stdClass();}$updates->response=['ac-fixture-theme'=>['theme'=>'ac-fixture-theme','new_version'=>'2.0','package'=>'/tmp/ac-theme-2.zip','url'=>'https://example.test']];set_site_transient('update_themes',$updates);
        $results=(new Theme_Upgrader(new Automatic_Upgrader_Skin()))->bulk_upgrade(['ac-fixture-theme']);$r=is_array($results)?($results['ac-fixture-theme']??false):$results;
    }
    elseif($action==='theme.version'){$extra=['version'=>wp_get_theme('ac-fixture-theme')->get('Version')];}
    elseif($action==='media'){
        $r=media_handle_sideload(['name'=>'fixture.png','tmp_name'=>'/tmp/ac-fixture.png','error'=>0,'size'=>filesize('/tmp/ac-fixture.png')],0);
        if(!is_wp_error($r)){$meta=wp_get_attachment_metadata($r);$extra=['url'=>wp_get_attachment_url($r),'sizes'=>array_keys($meta['sizes']??[])];}
    }
    $result=['ok'=>!is_wp_error($r)&&$r!==false,'code'=>is_wp_error($r)?$r->get_error_code():'']+$extra;
}catch(Throwable $e){$result=['ok'=>false,'class'=>get_class($e),'message'=>$e->getMessage()];}
ob_end_clean();header('Content-Type: application/json');echo json_encode($result);
"""
        self.exec_cmd(['php','-r',"file_put_contents('/srv/wp-content/plugins/ac-test-bridge.php',stream_get_contents(STDIN));"],body=bridge)
        def upload_zip(name,files):
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as z:
                for path,content in files.items():z.writestr(path,content)
            self.exec_cmd(['php','-r',"file_put_contents('/tmp/"+name+"',base64_decode(stream_get_contents(STDIN)));"],body=base64.b64encode(out.getvalue()).decode())
        for version in (1,2):
            upload_zip('ac-plugin-%s.zip'%version,{'ac-fixture/ac-fixture.php':"<?php\n/*\nPlugin Name: Angelcloud Fixture\nVersion: %s.0\n*/\nfunction ac_fixture_version(){return '%s.0';}\n"%(version,version)})
            upload_zip('ac-theme-%s.zip'%version,{'ac-fixture-theme/style.css':'/*\nTheme Name: Angelcloud Fixture\nVersion: %s.0\n*/'%version,'ac-fixture-theme/index.php':'<?php echo "fixture theme";'} )
        def request(action):
            response=self.exec_cmd(['curl','-sS','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','http://127.0.0.1:8080/wp-content/plugins/ac-test-bridge.php?action='+action])
            result=json.loads(response.stdout);self.assertTrue(result.get('ok'),result);return result
        request('plugin.install');self.assertEqual(request('plugin.version')['version'],'1.0')
        time.sleep(1.1)
        request('plugin.upgrade');self.assertEqual(request('plugin.version')['version'],'2.0')
        request('theme.install');request('theme.upgrade');self.assertEqual(request('theme.version')['version'],'2.0')
        self.exec_cmd(['php','-r',"$i=imagecreatetruecolor(400,300);imagepng($i,'/tmp/ac-fixture.png');"])
        result=request('media');self.assertIn('thumbnail',result['sizes'])
        path=urllib.parse.urlsplit(result['url']).path
        code=self.exec_cmd(['curl','-sS','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080'+path]).stdout
        self.assertEqual(code,'200')
        self.exec_cmd(['rm','/srv/wp-content/plugins/ac-test-bridge.php'])

    def test_full_lifecycle(self):
        self.sql("SET GLOBAL general_log_file='/tmp/wordpress-queries.log'; SET GLOBAL general_log=ON")
        inspect=self.rpc('inspect');self.assertTrue(inspect['operations']['site.install']['available']);self.assertFalse(inspect['tables']['users']['available'])
        install={'title':'My WordPress site','username':'owner','email':'owner@example.test','password':PASSWORD}
        self.sql('CREATE TABLE unrelated_existing_data(value INT); INSERT INTO unrelated_existing_data VALUES(42)')
        blocked=self.invoke('site.install',install);self.assertEqual(blocked['code'],'installation_blocked')
        self.assertEqual(self.sql('SELECT value FROM unrelated_existing_data').stdout.strip(),'42')
        self.sql('DROP TABLE unrelated_existing_data')
        wrong=self.exec_cmd(['env','WORDPRESS_DB_PASSWORD=wrong-test-password','php','/usr/local/libexec/angelcloud-wordpress-rpc.php','status'])
        self.assertEqual(json.loads(wrong.stdout)['state'],'unreachable')
        result=self.invoke('site.install',install);self.assertTrue(result.get('success'),result)
        inspect=self.rpc('inspect');self.assertFalse(inspect['operations']['site.install']['available']);self.assertTrue(inspect['operations']['dashboard.open']['available'])
        self.assertTrue(self.invoke('site.install',install).get('success'))
        result=self.rpc('read',{'protocol':1,'operation':'site.settings'});self.assertEqual(result['values']['title'],'My WordPress site')
        result=self.invoke('site.settings',{'title':'Updated site','tagline':'A persistent site'});self.assertTrue(result.get('success'),result)
        result=self.invoke('user.create',{'username':'writer','email':'writer@example.test','password':PASSWORD,'role':'subscriber'});self.assertTrue(result.get('success'),result)
        owner=self.find('owner');self.assertFalse(owner['actions']['user.delete']['available'])
        writer=self.find('writer');result=self.invoke('password.change',{'password':'changed password12!'},writer);self.assertTrue(result.get('success'),result)
        result=self.invoke('user.delete',{},self.find('writer'));self.assertTrue(result.get('success'),result)
        self.assertEqual(self.invoke('user.delete',{},writer)['code'],'stale_row')
        # Content and installed settings survive a fresh launcher preparation.
        self.exec_cmd(['sh','-c','printf media > /srv/wp-content/uploads/survives.txt; mkdir -p /srv/wp-content/plugins/persistent; printf plugin > /srv/wp-content/plugins/persistent/file.txt'])
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','prepare'])
        self.assertEqual(self.exec_cmd(['cat','/srv/wp-content/uploads/survives.txt']).stdout,'media')
        self.assertEqual(self.rpc('read',{'protocol':1,'operation':'site.settings'})['values']['title'],'Updated site')
        self.assertNotEqual(self.exec_cmd(['touch','/usr/local/share/wordpress/not-writable'],check=False).returncode,0)
        # The explicit no-field action upgrades a prior schema marker and opens the gate.
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)-1 WHERE option_name='db_version'")
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','gate'])
        self.assertNotEqual(self.exec_cmd(['test','-f','/tmp/wordpress/ready'],check=False).returncode,0)
        self.assertTrue(self.rpc('inspect')['operations']['database.upgrade']['available'])
        result=self.invoke('database.upgrade');self.assertTrue(result.get('success'),result)
        self.assertEqual(self.exec_cmd(['test','-f','/tmp/wordpress/ready']).returncode,0)
        self.assertTrue(self.invoke('database.upgrade').get('success'))
        self.assertTrue(self.invoke('user.create',{'username':'browser-user','email':'browser@example.test','password':PASSWORD,'role':'subscriber'}).get('success'))
        # Configure native pretty permalinks, then launch the unchanged PHP supervisor.
        self.exec_cmd(['php','/usr/local/libexec/wp-cli.phar','--path=/usr/local/share/wordpress','rewrite','structure','/%postname%/'])
        # A canonical URL configuration change must not require destructive reinstallation.
        alternate=self.exec_cmd(['env','WORDPRESS_SITE_URL=https://changed.example.test','php','/usr/local/libexec/angelcloud-wordpress-rpc.php','status'])
        self.assertEqual(json.loads(alternate.stdout)['state'],'current')
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)+1 WHERE option_name='db_version'")
        before=self.sql("SELECT option_value FROM wp_options WHERE option_name='db_version'").stdout
        self.assertEqual(self.invoke('database.upgrade')['code'],'operation_unavailable')
        self.assertEqual(self.sql("SELECT option_value FROM wp_options WHERE option_name='db_version'").stdout,before)
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)-1 WHERE option_name='db_version'")
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','gate'])
        # Launch the unchanged PHP supervisor with WordPress's Apache extension.
        subprocess.run(['docker','exec','-d','-u','1000',self.container,'sh','-c','exec sh /angel-src/catalog/wordpress/rootfs/usr/local/bin/angelcloud-wordpress >/tmp/wordpress.log 2>&1'],check=True,capture_output=True)
        for _ in range(100):
            if self.exec_cmd(['test','-S','/tmp/wordpress/php-apache/php-fpm.sock'],check=False).returncode==0:break
            time.sleep(.1)
        def http(path):return self.exec_cmd(['curl','-sS','-o','/tmp/response','-w','%{http_code}','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','http://127.0.0.1:8080'+path],check=False).stdout
        for _ in range(100):
            code=http('/wp-content/uploads/survives.txt')
            if code=='200':break
            time.sleep(.1)
        self.assertEqual(code,'200',self.exec_cmd(['cat','/tmp/wordpress.log']).stdout)
        self.exec_cmd(['sh','-c','printf "<?php echo 123;" > /srv/wp-content/uploads/denied.php; mkdir -p /srv/wp-content/upgrade /srv/wp-content/upgrade-temp-backup; printf secret > /srv/wp-content/upgrade/private.txt; printf secret > /srv/wp-content/upgrade-temp-backup/private.txt'])
        for path in ['/wp-content/uploads/denied.php','/wp-content/uploads/denied.php/extra','/wp-content/upgrade/private.txt','/wp-content/upgrade-temp-backup/private.txt','/wp-config.php','/wp-content/.angelcloud.lock']:self.assertEqual(http(path),'403',path)
        self.exec_cmd(['curl','-sS','-c','/tmp/login-cookies','-o','/dev/null','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','http://127.0.0.1:8080/wp-login.php'])
        login=self.exec_cmd(['curl','-sS','-b','/tmp/login-cookies','-c','/tmp/login-cookies','-o','/tmp/login-body','-D','/tmp/login-headers','-H','Cookie: wordpress_test_cookie=WP%20Cookie%20check','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','--data-binary','@-','http://127.0.0.1:8080/wp-login.php'],body=urllib.parse.urlencode({'log':'owner','pwd':PASSWORD,'wp-submit':'Log In','testcookie':'1'}))
        headers=self.exec_cmd(['cat','/tmp/login-headers']).stdout
        if 'wordpress_logged_in_' not in headers:
            auth=self.exec_cmd(['php','-r',"require '/usr/local/share/wordpress/wp-load.php'; $u=wp_authenticate('owner',wp_slash(stream_get_contents(STDIN))); echo json_encode(is_wp_error($u)?$u->get_error_codes():['authenticated']);"],body=PASSWORD).stdout
            import re
            html=self.exec_cmd(['cat','/tmp/login-body']).stdout
            error=re.search(r'<div id="login_error"[^>]*>(.*?)</div>',html,re.S)
            detail=re.sub('<[^>]+>',' ',error.group(1)) if error else 'No login_error element'
            self.fail('Administrator login did not set a session cookie: '+auth+' '+detail.replace(PASSWORD,'[redacted]'))
        def browser_login(username,password):
            self.exec_cmd(['curl','-sS','-o','/dev/null','-D','/tmp/check-login','-H','Cookie: wordpress_test_cookie=WP%20Cookie%20check','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','--data-binary','@-','http://127.0.0.1:8080/wp-login.php'],body=urllib.parse.urlencode({'log':username,'pwd':password,'testcookie':'1'}))
            return 'wordpress_logged_in_' in self.exec_cmd(['cat','/tmp/check-login']).stdout
        self.assertTrue(browser_login('browser-user',PASSWORD))
        self.assertTrue(self.invoke('password.change',{'password':PASSWORD+' changed'},self.find('browser-user')).get('success'))
        self.assertTrue(browser_login('browser-user',PASSWORD+' changed'))
        self.assertFalse(browser_login('browser-user',PASSWORD))
        self.assertEqual(http('/'),'200')
        self.assertEqual(http('/a-pretty-permalink/'),'404')
        self.extension_and_media_checks()
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)-1 WHERE option_name='db_version'")
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','gate'])
        self.assertEqual(http('/'),'503')
        self.assertTrue(self.invoke('database.upgrade').get('success'))
        self.assertEqual(http('/'),'200')
        log=subprocess.check_output(['docker','exec',self.db,'cat','/tmp/wordpress-queries.log'],text=True)
        self.assertNotIn(PASSWORD,log);self.assertNotIn(DB_PASSWORD,log);self.assertNotIn('changed password12!',log);self.assertNotIn('test-only',log)
