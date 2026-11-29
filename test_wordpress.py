"""WordPress catalog contracts and opt-in real PHP/lighttpd/MariaDB lifecycle."""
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

from runtime_test_support import lua_sdk_path
from update_versions import package_entry

ROOT=Path(__file__).resolve().parent
TREE=ROOT/'catalog/wordpress'
LUA_SDK = lua_sdk_path('wordpress')
IMAGE=os.environ.get('ANGELCLOUD_WORDPRESS_IMAGE')
ARTIFACTS=Path(os.environ.get('ANGELCLOUD_WORDPRESS_ARTIFACTS','/tmp/angelcloud-wordpress-artifacts'))
PASSWORD="test-only '\" \\ $() admin12!"
DB_PASSWORD='test-only database12!'

class WordPressManifestTest(unittest.TestCase):
    def test_lighttpd_php_packages_and_isolated_database(self):
        php=json.loads((ROOT/'catalog/php-8-apache/runtime.json').read_text())
        lighttpd=json.loads((ROOT/'catalog/php-8/runtime.json').read_text())
        wp=json.loads((TREE/'runtime.json').read_text())
        def package_names(manifest):
            definition = manifest['runtime']
            pin = package_entry(definition, 'php85')
            return ['php85' if package == pin else package for package in definition['packages']]

        self.assertEqual(package_names(lighttpd), package_names(wp))
        self.assertEqual(set(package_names(wp)), (set(package_names(php)) - {'apache24'}) | {'lighttpd'})
        self.assertFalse(any('server' in package and ('mariadb' in package or 'mysql' in package) for package in wp['runtime']['packages']))
        self.assertEqual(wp['runtime']['required_mount_path'],'wp-content')
        self.assertIsNone(wp['runtime']['required_envs'])
        self.assertEqual(wp['runtime']['envs']['WORDPRESS_SUB_PATH'],'/')
        d=json.loads((TREE/'rootfs/usr/local/share/angelcloud/wordpress/descriptor.json').read_text())
        connect=d['operations']['site.configure']
        self.assertTrue(connect['post_install'])
        self.assertEqual(connect['fields']['database']['type'],'service')
        self.assertEqual(connect['fields']['database']['runtime'],'mariadb')
        self.assertNotIn('site_url',connect['fields'])
        for operation in ['site.install','site.settings']:
            self.assertEqual(d['operations'][operation]['fields']['site_url']['default'],'{url}')
            self.assertTrue(d['operations'][operation]['read'])
        self.assertEqual(connect['fields']['database_password']['type'],'password')
        self.assertEqual(d['operations']['database.upgrade']['fields'],{})
        self.assertNotIn('post_install',d['operations']['database.upgrade'])
        self.assertTrue(d['operations']['site.install']['post_install'])
        self.assertEqual(d['operations']['dashboard.open']['link']['path'],'/wp-admin/')
        for key in ['user.create','password.change','user.delete']:self.assertTrue(d['operations'][key]['hidden'])
        config=(TREE/'rootfs/usr/local/share/angelcloud/wordpress/wp-config.php').read_text()
        self.assertNotIn('AUTOMATIC_UPDATER_DISABLED',config)
        self.assertNotIn('DISALLOW_FILE_MODS',config)

@unittest.skipUnless(shutil.which('php'),'PHP unavailable')
class WordPressSettingsTest(unittest.TestCase):
    def php(self, code, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            source=(TREE/'rootfs/usr/local/share/angelcloud/wordpress/common.php').read_text()
            source=source.replace("const AC_CONTENT = '/srv/wp-content';",'const AC_CONTENT = '+json.dumps(tmp)+';')
            helper=Path(tmp)/'common.php';helper.write_text(source)
            script='<?php require '+json.dumps(str(helper))+';'+code
            result=subprocess.run(['php'],input=script,text=True,capture_output=True,env={**os.environ,**(env or {})})
            self.assertEqual(result.returncode,0,result.stderr)
            return json.loads(result.stdout)

    def test_public_subpath(self):
        code=(
            '$GLOBALS["ac_settings_override"]=["site_url"=>"https://wordpress.example.test/"];'
            'try { echo json_encode(ac_url()); } catch (RuntimeException $e) { echo "null"; }'
        )
        for path, suffix in [('', ''), ('/', ''), ('/blog/', '/blog'), ('/sites/my-blog', '/sites/my-blog')]:
            with self.subTest(path=path):
                self.assertEqual(self.php(code, {'WORDPRESS_SUB_PATH': path}), 'https://wordpress.example.test'+suffix)
        for path in ['blog', '//blog', '/blog//', '/a/../b', '/a%2fb', '/a b', '/a?b', '/a;#', '/'+'a'*128]:
            with self.subTest(path=path):
                self.assertIsNone(self.php(code, {'WORDPRESS_SUB_PATH': path}))

    def test_custom_database_endpoints(self):
        result=self.php(r"""
$out=[];
foreach (['db.example.com:3306','192.0.2.1:3306','[2001:db8::1]:3306','[::1]:5432'] as $endpoint) {
    $GLOBALS['ac_settings_override']=['database'=>$endpoint];
    $out[]=ac_database_endpoint();
}
echo json_encode($out);
""")
        self.assertEqual(result,[['db.example.com',3306],['192.0.2.1',3306],['2001:db8::1',3306],['::1',5432]])

    def test_official_salts_are_parsed_as_data_and_offline_fallback_is_unique(self):
        result=self.php(r"""
$fixture='';$expected=[];
foreach(ac_salt_names() as $i=>$name){$value=str_repeat(chr(65+$i),64);$expected[$name]=$value;$fixture.="define('".$name."', '".$value."');\n";}
$fixture.="file_put_contents(AC_CONTENT.'/executed','bad');";
$parsed=ac_new_salts(function()use($fixture){return $fixture;});
$fallback=ac_new_salts(function(){return false;});
$again=ac_new_salts(function(){throw new RuntimeException('network');});
echo json_encode(['matches'=>$parsed===$expected,'executed'=>file_exists(AC_CONTENT.'/executed'),'fallback_count'=>count(array_unique($fallback)),'lengths'=>array_map('strlen',array_values($fallback)),'fresh'=>$fallback!==$again,'rejects_partial'=>ac_parse_salts("define('AUTH_KEY', 'short');")===null]);
""")
        self.assertTrue(result['matches']);self.assertFalse(result['executed'])
        self.assertEqual(result['fallback_count'],8);self.assertEqual(result['lengths'],[64]*8)
        self.assertTrue(result['fresh']);self.assertTrue(result['rejects_partial'])

    def test_private_file_precedes_legacy_environment_and_is_not_executed(self):
        result=self.php(r"""
$legacy=ac_settings();
$saved=['format'=>1,'database'=>'saved.default.internal:3306','database_password'=>'saved-secret','salts'=>['AUTH_KEY'=>'literal <?php exit(99);']];
ac_atomic_write(AC_SETTINGS,json_encode($saved));
$read=ac_settings();
$private=(fileperms(AC_SETTINGS)&0077)===0;
unlink(AC_SETTINGS);symlink(AC_CONTENT.'/common.php',AC_SETTINGS);
try {ac_settings();$refused=false;}catch(RuntimeException $e){$refused=$e->getMessage()==='configuration';}
echo json_encode(['legacy'=>$legacy['database'],'saved'=>$read===$saved,'private'=>$private,'refused_symlink'=>$refused]);
""",env={'WORDPRESS_DB_HOST':'legacy.default.internal:3306'})
        self.assertEqual(result['legacy'],'legacy.default.internal:3306')
        self.assertTrue(result['saved']);self.assertTrue(result['private']);self.assertTrue(result['refused_symlink'])

@unittest.skipUnless(IMAGE and shutil.which('docker'),'Set ANGELCLOUD_WORDPRESS_IMAGE for native checks')
class WordPressLifecycleTest(unittest.TestCase):
    subpath=''

    @classmethod
    def setUpClass(cls):
        for name,digest in [('wordpress-7.1.5.tar.gz','053857d980eaee8702c617c685948becb9be2523ba0dcbc98e4dbb2300367c79'),('wp-cli-2.12.0.phar','ce34ddd838f7351d6759068d09793f26755463b4a4610a5a5c0a97b68220d85c')]:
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
        env={'PORT':'8080','ANGEL_LIGHTTPD':'/usr/sbin/lighttpd','ANGEL_LIGHTTPD_MIME':'/etc/lighttpd/mime.conf'}
        if cls.subpath:
            env['WORDPRESS_SUB_PATH']=cls.subpath
        args=['docker','run','-d','--rm','--network',cls.network,'--entrypoint','sleep','--tmpfs','/srv/wp-content:uid=1000,gid=1000,mode=0755','--tmpfs','/tmp:mode=1777','-v',f'{ROOT}:/angel-src:ro','-v',f'{ARTIFACTS}:/angel-artifacts:ro']
        for key,value in env.items():args+=['-e',key+'='+value]
        cls.container=subprocess.check_output(args+[IMAGE,'infinity'],text=True).strip()
        cls.addClassCleanup(subprocess.run,['docker','rm','-f',cls.container],capture_output=True)
        sdk = f"/angel-src/{LUA_SDK.relative_to(ROOT)}"
        cls.exec_cmd(['sh', '-ec', '''
mkdir -p /usr/local/share/angelcloud /usr/local/share/wordpress-seed /usr/local/libexec
ln -s "$1" /usr/local/share/angelcloud/lua
ln -s /angel-src/catalog/wordpress/rootfs/usr/local/share/angelcloud/wordpress /usr/local/share/angelcloud/wordpress
tar -xzf /angel-artifacts/wordpress-7.1.5.tar.gz -C /usr/local/share
mv /usr/local/share/wordpress/wp-content /usr/local/share/wordpress-seed/
ln -s /srv/wp-content /usr/local/share/wordpress/wp-content
cp /angel-src/catalog/wordpress/rootfs/usr/local/share/angelcloud/wordpress/wp-config.php /usr/local/share/wordpress/wp-config.php
ln -s /angel-artifacts/wp-cli-2.12.0.phar /usr/local/libexec/wp-cli.phar
ln -s /angel-src/catalog/wordpress/rootfs/usr/local/libexec/angelcloud-wordpress-rpc.php /usr/local/libexec/angelcloud-wordpress-rpc.php
chmod 755 /usr/local/share/wordpress
''', 'setup', sdk], root=True, timeout=40)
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
            response=self.exec_cmd(['curl','-sS','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','http://127.0.0.1:8080'+self.subpath+'/wp-content/plugins/ac-test-bridge.php?action='+action])
            result=json.loads(response.stdout);self.assertTrue(result.get('ok'),result);return result
        request('plugin.install');self.assertEqual(request('plugin.version')['version'],'1.0')
        time.sleep(1.1)
        request('plugin.upgrade');self.assertEqual(request('plugin.version')['version'],'2.0')
        request('theme.install');request('theme.upgrade');self.assertEqual(request('theme.version')['version'],'2.0')
        self.exec_cmd(['php','-r',"$i=imagecreatetruecolor(400,300);imagepng($i,'/tmp/ac-fixture.png');"])
        result=request('media');self.assertIn('thumbnail',result['sizes'])
        path=urllib.parse.urlsplit(result['url']).path
        self.assertTrue(path.startswith(self.subpath+'/wp-content/uploads/'),path)
        code=self.exec_cmd(['curl','-sS','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080'+path]).stdout
        self.assertEqual(code,'200')
        self.exec_cmd(['rm','/srv/wp-content/plugins/ac-test-bridge.php'])

    def test_full_lifecycle(self):
        self.sql("SET GLOBAL general_log_file='/tmp/wordpress-queries.log'; SET GLOBAL general_log=ON")
        inspect=self.rpc('inspect');self.assertTrue(inspect['operations']['site.configure']['available']);self.assertFalse(inspect['operations']['site.install']['available']);self.assertFalse(inspect['tables']['users']['available'])
        config_path='/srv/wp-content/.angelcloud-wordpress.json'
        self.assertNotEqual(self.exec_cmd(['test','-f',config_path],check=False).returncode,0)
        self.assertEqual(self.rpc('read',{'protocol':1,'operation':'site.configure'})['values'],{})
        connection={'database':'mariadb.default.internal:3306','database_name':'wordpress','database_user':'wordpress','database_password':DB_PASSWORD}
        # Wrong credentials do not save a configuration or expose secrets.
        rejected=self.invoke('site.configure',{**connection,'database_password':'wrong-test-password'})
        self.assertEqual(rejected['code'],'connection_failed')
        self.assertNotEqual(self.exec_cmd(['test','-f',config_path],check=False).returncode,0)
        self.sql('CREATE TABLE unrelated_existing_data(value INT); INSERT INTO unrelated_existing_data VALUES(42)')
        blocked=self.invoke('site.configure',connection);self.assertEqual(blocked['code'],'connection_failed')
        self.assertEqual(self.sql('SELECT value FROM unrelated_existing_data').stdout.strip(),'42')
        self.sql('DROP TABLE unrelated_existing_data')
        result=self.invoke('site.configure',connection);self.assertTrue(result.get('success'),result)
        self.assertTrue(self.rpc('inspect')['operations']['site.install']['available'])
        # The setup action is the only writer; discovery/read never generate salts.
        private=json.loads(self.exec_cmd(['cat',config_path]).stdout)
        self.assertEqual(len(private['salts']),8)
        self.assertTrue(all(len(v)>=32 for v in private['salts'].values()))
        mode=self.exec_cmd(['stat','-c','%a',config_path]).stdout.strip();self.assertEqual(mode,'600')
        safe=self.rpc('read',{'protocol':1,'operation':'site.configure'})['values']
        self.assertEqual(safe['database'],connection['database']);self.assertNotIn('database_password',safe);self.assertNotIn('salts',safe)
        self.assertNotIn(DB_PASSWORD,json.dumps(self.rpc('describe'))+json.dumps(inspect)+json.dumps(safe))
        self.assertTrue(self.invoke('site.configure',connection).get('success'))
        self.assertEqual(json.loads(self.exec_cmd(['cat',config_path]).stdout)['salts'],private['salts'])
        # An unrelated schema is also rejected if it appears after configuration.
        install={'title':'My WordPress site','username':'owner','email':'owner@example.test','password':PASSWORD,'site_url':'https://wordpress.example.test'}
        self.sql('CREATE TABLE unrelated_existing_data(value INT); INSERT INTO unrelated_existing_data VALUES(42)')
        self.assertEqual(self.invoke('site.install',install)['code'],'installation_blocked')
        self.sql('DROP TABLE unrelated_existing_data')
        self.assertNotIn('site_url',private)
        self.assertEqual(self.rpc('read',{'protocol':1,'operation':'site.install'})['values'],{})
        for invalid in ['http://wordpress.example.test','https://wordpress.example.test/path']:
            self.assertEqual(self.invoke('site.install',{**install,'site_url':invalid})['code'],'validation_failed')
        self.assertNotIn('site_url',json.loads(self.exec_cmd(['cat',config_path]).stdout))
        result=self.invoke('site.install',install);self.assertTrue(result.get('success'),result)
        installed=json.loads(self.exec_cmd(['cat',config_path]).stdout)
        self.assertEqual(installed['site_url'],install['site_url'])
        self.assertEqual(installed['salts'],private['salts'])
        private=installed
        self.assertEqual(self.rpc('read',{'protocol':1,'operation':'site.install'})['values']['site_url'],install['site_url'])
        inspect=self.rpc('inspect');self.assertFalse(inspect['operations']['site.install']['available']);self.assertTrue(inspect['operations']['dashboard.open']['available'])
        self.assertEqual(self.rpc('describe')['operations']['dashboard.open']['link']['path'],self.subpath+'/wp-admin/')
        self.assertEqual(self.sql("SELECT option_value FROM wp_options WHERE option_name='siteurl'").stdout.strip(),install['site_url']+self.subpath)
        self.assertTrue(self.invoke('site.install',install).get('success'))
        result=self.rpc('read',{'protocol':1,'operation':'site.settings'});self.assertEqual(result['values']['title'],'My WordPress site')
        settings={'title':'Updated site','tagline':'A persistent site','site_url':install['site_url']}
        result=self.invoke('site.settings',settings);self.assertTrue(result.get('success'),result)
        result=self.invoke('user.create',{'username':'writer','email':'writer@example.test','password':PASSWORD,'role':'subscriber'});self.assertTrue(result.get('success'),result)
        owner=self.find('owner');self.assertFalse(owner['actions']['user.delete']['available'])
        writer=self.find('writer');result=self.invoke('password.change',{'password':'changed password12!'},writer);self.assertTrue(result.get('success'),result)
        result=self.invoke('user.delete',{},self.find('writer'));self.assertTrue(result.get('success'),result)
        self.assertEqual(self.invoke('user.delete',{},writer)['code'],'stale_row')
        # Content and installed settings survive a fresh launcher preparation.
        self.exec_cmd(['sh','-c','printf media > /srv/wp-content/uploads/survives.txt; mkdir -p /srv/wp-content/plugins/persistent; printf plugin > /srv/wp-content/plugins/persistent/file.txt'])
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','prepare'])
        self.exec_cmd(['rm','-rf','/tmp/wordpress'])
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','prepare'])
        self.assertEqual(json.loads(self.exec_cmd(['cat',config_path]).stdout)['salts'],private['salts'])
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
        # Configure and publish a post with a native pretty permalink.
        self.exec_cmd(['php','/usr/local/libexec/wp-cli.phar','--path=/usr/local/share/wordpress','rewrite','structure','/%postname%/'])
        self.exec_cmd(['php','/usr/local/libexec/wp-cli.phar','--path=/usr/local/share/wordpress','post','create','--post_name=runtime-permalink','--post_title=Runtime permalink check','--post_content=Published permalink content','--post_status=publish'])
        # Connection changes reuse salts, validate before replacing, and apply
        # immediately without environment releases or destructive reinstallation.
        alternate={**settings,'site_url':'https://changed.example.test'}
        self.assertTrue(self.invoke('site.settings',alternate).get('success'))
        self.assertEqual(self.rpc('read',{'protocol':1,'operation':'site.settings'})['values']['site_url'],alternate['site_url'])
        self.assertNotIn('site_url',self.rpc('read',{'protocol':1,'operation':'site.configure'})['values'])
        self.assertTrue(self.invoke('site.configure',connection).get('success'))
        saved=json.loads(self.exec_cmd(['cat',config_path]).stdout)
        self.assertEqual(saved['site_url'],alternate['site_url'])
        self.assertEqual(saved['salts'],private['salts'])
        self.assertEqual(self.invoke('site.settings',{**settings,'site_url':'http://invalid.example.test'})['code'],'validation_failed')
        self.assertEqual(json.loads(self.exec_cmd(['cat',config_path]).stdout)['site_url'],alternate['site_url'])
        self.assertTrue(self.invoke('site.settings',settings).get('success'))
        self.assertEqual(self.invoke('site.configure',{**connection,'database_password':'wrong-test-password'})['code'],'connection_failed')
        self.assertEqual(self.rpc('inspect')['operations']['dashboard.open']['available'],True)
        # An existing database without a saved address can be repaired from Site
        # settings; traffic stays gated until the address is configured.
        self.exec_cmd(['php','-r',"$p='/srv/wp-content/.angelcloud-wordpress.json';$s=json_decode(file_get_contents($p),true);unset($s['site_url']);file_put_contents($p,json_encode($s));"])
        self.exec_cmd(['php','/usr/local/libexec/angelcloud-wordpress-rpc.php','gate'])
        inspect=self.rpc('inspect');self.assertTrue(inspect['operations']['site.settings']['available']);self.assertFalse(inspect['operations']['dashboard.open']['available'])
        self.assertNotIn('site_url',self.rpc('read',{'protocol':1,'operation':'site.settings'})['values'])
        self.assertTrue(self.invoke('site.settings',settings).get('success'))
        self.assertTrue(self.rpc('inspect')['operations']['dashboard.open']['available'])
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)+1 WHERE option_name='db_version'")
        before=self.sql("SELECT option_value FROM wp_options WHERE option_name='db_version'").stdout
        self.assertEqual(self.invoke('database.upgrade')['code'],'operation_unavailable')
        self.assertEqual(self.sql("SELECT option_value FROM wp_options WHERE option_name='db_version'").stdout,before)
        # Move from one version ahead to one behind before exercising the startup gate.
        self.sql("UPDATE wp_options SET option_value=CAST(option_value AS UNSIGNED)-2 WHERE option_name='db_version'")
        # Let the launcher detect the older schema on startup.
        subprocess.run(['docker','exec','-d','-u','1000',self.container,'sh','-c','exec sh /angel-src/catalog/wordpress/rootfs/usr/local/bin/angelcloud-wordpress >/tmp/wordpress.log 2>&1'],check=True,capture_output=True)
        for _ in range(100):
            if self.exec_cmd(['test','-S','/tmp/wordpress/web/php-fpm.sock'],check=False).returncode==0:break
            time.sleep(.1)
        def http(path):return self.exec_cmd(['curl','-sS','-o','/tmp/response','-w','%{http_code}','-H','Host: wordpress.example.test','-H','X-Forwarded-Proto: https','http://127.0.0.1:8080'+self.subpath+path],check=False).stdout
        for _ in range(100):
            code=http('/')
            if code=='503':break
            time.sleep(.1)
        self.assertEqual(code,'503',self.exec_cmd(['cat','/tmp/wordpress.log']).stdout)
        self.assertIn('waiting for a database upgrade',self.exec_cmd(['cat','/tmp/response']).stdout)
        self.assertEqual(http('/wp-login.php'),'503')
        self.assertTrue(self.invoke('database.upgrade').get('success'))
        self.assertEqual(http('/wp-content/uploads/survives.txt'),'200')
        self.assertEqual(http('/angelcloud-maintenance.html'),'404')
        if self.subpath:
            def external(path):
                return self.exec_cmd(['curl','-sS','-o','/dev/null','-w','%{http_code} %{redirect_url}','http://127.0.0.1:8080'+path]).stdout.strip()
            self.assertEqual(external('/?keep=1'),'302 http://127.0.0.1:8080'+self.subpath+'/?keep=1')
            self.assertEqual(external(self.subpath),'302 http://127.0.0.1:8080'+self.subpath+'/')
            self.assertEqual(external('/index.php'),'404')
            self.assertEqual(external(self.subpath+'-other/index.php'),'404')
        self.assertEqual(http('/runtime-permalink/'),'200')
        self.assertIn('Published permalink content',self.exec_cmd(['cat','/tmp/response']).stdout)
        self.assertEqual(http('/wp-json/wp/v2/posts?slug=runtime-permalink'),'200')
        posts=json.loads(self.exec_cmd(['cat','/tmp/response']).stdout)
        self.assertEqual([post['slug'] for post in posts],['runtime-permalink'])
        self.assertEqual(http('/wp-admin/css/common.min.css'),'200')
        self.assertEqual(http('/wp-admin'),'301')
        self.assertEqual(http('/wp-admin/'),'302')
        self.assertEqual(http('/missing.php'),'404')

        self.exec_cmd(['sh','-c','printf "<?php echo 123;" > /srv/wp-content/uploads/denied.php; mkdir -p /srv/wp-content/upgrade /srv/wp-content/upgrade-temp-backup; printf secret > /srv/wp-content/upgrade/private.txt; printf secret > /srv/wp-content/upgrade-temp-backup/private.txt; printf test > /srv/wp-content/uploads/.htaccess'])
        denied_paths=[
            '/wp-content/uploads/denied.php','/wp-content/uploads/denied.php/extra',
            '/wp-content/uploads/.htaccess','/wp-content/upgrade/private.txt',
            '/wp-content/upgrade-temp-backup/private.txt','/wp-config.php',
            '/wp-content/.angelcloud.lock','/wp-content/.angelcloud-wordpress.json',
            '/wp-admin/includes/admin.php','/wp-includes/version.php',
            '/wp-includes/js/tinymce/langs/wp-langs.php','/wp-includes/theme-compat/header.php',
        ]
        for path in denied_paths:
            with self.subTest(path=path):
                self.assertEqual(http(path),'403')
        # Real TLS + a browser-style cookie jar: do not forge TEST_COOKIE.
        # socat is fixture-only TLS termination; PHP sees the same forwarded
        # HTTPS header as it receives from kproxy in production.
        self.exec_cmd(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=wordpress.example.test','-addext','subjectAltName=DNS:wordpress.example.test','-keyout','/tmp/wordpress-test.key','-out','/tmp/wordpress-test.crt'])
        subprocess.run(['docker','exec','-d','-u','1000',self.container,'socat','OPENSSL-LISTEN:8443,reuseaddr,fork,cert=/tmp/wordpress-test.crt,key=/tmp/wordpress-test.key,verify=0','TCP:127.0.0.1:8080'],check=True,capture_output=True)
        tls=['curl','-sS','--noproxy','*','--cacert','/tmp/wordpress-test.crt','--connect-to','wordpress.example.test:443:127.0.0.1:8443','-H','X-Forwarded-Proto: https']
        for _ in range(100):
            check=self.exec_cmd(tls+['-o','/dev/null','https://wordpress.example.test'+self.subpath+'/wp-login.php'],check=False)
            if check.returncode==0:break
            time.sleep(.1)
        self.assertEqual(check.returncode,0,check.stderr)
        self.exec_cmd(tls+['-c','/tmp/login-cookies','-o','/dev/null','https://wordpress.example.test'+self.subpath+'/wp-login.php'])
        cookies=self.exec_cmd(['cat','/tmp/login-cookies']).stdout
        self.assertIn('wordpress_test_cookie',cookies)
        login=self.exec_cmd(tls+['-b','/tmp/login-cookies','-c','/tmp/login-cookies','-o','/tmp/login-body','-D','/tmp/login-headers','--data-binary','@-','https://wordpress.example.test'+self.subpath+'/wp-login.php'],body=urllib.parse.urlencode({'log':'owner','pwd':PASSWORD,'wp-submit':'Log In','testcookie':'1'}))
        headers=self.exec_cmd(['cat','/tmp/login-headers']).stdout
        if 'wordpress_logged_in_' not in headers:
            auth=self.exec_cmd(['php','-r',"require '/usr/local/share/wordpress/wp-load.php'; $u=wp_authenticate('owner',wp_slash(stream_get_contents(STDIN))); echo json_encode(is_wp_error($u)?$u->get_error_codes():['authenticated']);"],body=PASSWORD).stdout
            import re
            html=self.exec_cmd(['cat','/tmp/login-body']).stdout
            error=re.search(r'<div id="login_error"[^>]*>(.*?)</div>',html,re.S)
            detail=re.sub('<[^>]+>',' ',error.group(1)) if error else 'No login_error element'
            self.fail('Administrator login did not set a session cookie: '+auth+' '+detail.replace(PASSWORD,'[redacted]'))
        def browser_login(username,password):
            self.exec_cmd(tls+['-c','/tmp/user-login-cookies','-o','/dev/null','https://wordpress.example.test'+self.subpath+'/wp-login.php'])
            self.exec_cmd(tls+['-b','/tmp/user-login-cookies','-c','/tmp/user-login-cookies','-o','/tmp/user-login-body','-D','/tmp/check-login','--data-binary','@-','https://wordpress.example.test'+self.subpath+'/wp-login.php'],body=urllib.parse.urlencode({'log':username,'pwd':password,'testcookie':'1'}))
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
        # A deployment from the previous adapter imports existing environment
        # secrets once. Subsequent processes need none of those environment values.
        migrate=r"""require '/usr/local/share/angelcloud/wordpress/common.php';
$s=json_decode(stream_get_contents(STDIN),true);
foreach(['database'=>'DB_HOST','database_name'=>'DB_NAME','database_user'=>'DB_USER','database_password'=>'DB_PASSWORD','site_url'=>'SITE_URL'] as $key=>$env){putenv('WORDPRESS_'.$env.'='.$s[$key]);}
foreach(ac_salt_names() as $key){putenv('WORDPRESS_'.$key.'='.$s['salts'][$key]);}
unlink(AC_SETTINGS);ac_prepare();"""
        self.exec_cmd(['php','-r',migrate],body=json.dumps(private))
        imported=json.loads(self.exec_cmd(['cat',config_path]).stdout)
        self.assertEqual(imported['salts'],private['salts'])
        self.assertEqual(imported['database_password'],DB_PASSWORD)
        self.assertTrue(self.rpc('inspect')['operations']['dashboard.open']['available'])


class WordPressSubPathLifecycleTest(WordPressLifecycleTest):
    subpath='/sites/blog'
