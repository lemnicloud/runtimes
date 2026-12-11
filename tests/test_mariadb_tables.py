"""Opt-in MariaDB 11.8 native tables and account/database lifecycle tests."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from tests.runtime_test_support import lua_sdk_path

ROOT=Path(__file__).resolve().parent.parent
IMAGE=os.environ.get('ANGELBASE_MARIADB_TABLES_IMAGE')
PASSWORD="test-only '\" \\ $() unicode界12!"

@unittest.skipUnless(IMAGE and shutil.which('docker'),'Opt-in MariaDB table test image not configured')
class MariaDBTablesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='acmdb-tables-');cls.addClassCleanup(cls.tmp.cleanup)
        root=Path(cls.tmp.name);root.chmod(0o755)
        for name,source in [('start.sh','rootfs/usr/local/bin/angelbase-mariadb'),('password.sh','rootfs/usr/local/libexec/angelbase-mariadb-password')]:
            data=(ROOT/'catalog/mariadb'/source).read_text().replace('/usr/local/libexec/mariadbd','/usr/sbin/mariadbd').replace('/usr/local/bin/mariadb','/usr/bin/mariadb').replace('--basedir=/usr/local','--basedir=/usr')
            (root/name).write_text(data)
        cls.container=subprocess.check_output(['docker','run','-d','--rm','--entrypoint','sleep','--tmpfs','/srv/data:uid=1000,gid=1000,mode=0700','--tmpfs','/tmp:mode=1777','-v',f'{ROOT}:/angel-src:ro','-v',f'{root}:/angel-tests:ro',IMAGE,'infinity'],text=True).strip()
        cls.addClassCleanup(subprocess.run,['docker','rm','-f',cls.container],capture_output=True)
        sdk = f"/angel-src/{lua_sdk_path('mariadb').relative_to(ROOT)}"
        cls.run_cmd(['sh', '-ec', '''
mkdir -p /usr/local/share/angelbase /usr/local/libexec
ln -sfn "$1" /usr/local/share/angelbase/lua
ln -sfn /angel-src/catalog/mariadb/rootfs/usr/local/share/angelbase/mariadb /usr/local/share/angelbase/mariadb
ln -sfn /usr/bin/mariadb /usr/local/bin/mariadb
ln -sfn /usr/bin/openssl /usr/local/bin/openssl
''', 'setup', sdk], root=True)
        cls.run_cmd(['lua5.4','-e','require("posix.unistd")'])
        subprocess.run(['docker','exec','-d','-u','1000',cls.container,'sh','-c','exec sh /angel-tests/start.sh >/tmp/service.log 2>&1'],check=True,capture_output=True)
        for _ in range(100):
            if cls.run_cmd(['test','-f','/tmp/mariadb/awaiting-setup'],check=False).returncode==0:break
            time.sleep(.05)
        cls.run_cmd(['sh','/angel-tests/password.sh'],body=PASSWORD+'\n',timeout=150)
        cls.sql("SET GLOBAL general_log_file='/tmp/general.log'; SET GLOBAL general_log=ON;")

    @classmethod
    def cmd(cls,args,root=False):return ['docker','exec','-i','-u','0' if root else '1000',cls.container]+args
    @classmethod
    def run_cmd(cls,args,body=None,root=False,timeout=20,check=True):
        result=subprocess.run(cls.cmd(args,root),input=body,text=True,capture_output=True,timeout=timeout)
        if check and result.returncode:raise AssertionError(result.stderr)
        return result
    @classmethod
    def sql(cls,sql):
        return cls.run_cmd(['/usr/bin/mariadb','--no-defaults','--protocol=socket','--socket=/tmp/mariadb/mariadb.sock','--user=root','--skip-password','--batch','--raw','--skip-column-names','-e',sql]).stdout.strip()
    def rpc(self,method,request,prefix=''):
        code=prefix+'arg={'+json.dumps(method)+'};dofile("/angel-src/catalog/mariadb/rootfs/usr/local/libexec/angelbase-svc-rpc")'
        result=self.run_cmd(['env','LUA_PATH=/usr/local/share/angelbase/lua/?.lua;;','lua5.4','-e',code],body=json.dumps(request),check=False)
        self.assertNotIn(PASSWORD,result.stdout+result.stderr)
        try:return json.loads(result.stdout.splitlines()[-1])
        except (ValueError,IndexError):self.fail(result.stderr+result.stdout)
    def rows(self,table,query=None):return self.rpc('read',{'protocol':1,'table':table,'query':query or {}})
    def find(self,table,name):
        query={'limit':100}
        while True:
            page=self.rows(table,query);self.assertIn('rows',page)
            for row in page['rows']:
                if row['values'].get('username' if table=='users' else 'database')==name:return row
            if not page.get('next_cursor'):self.fail('Missing row '+name)
            query={'limit':100,'cursor':page['next_cursor']}
    def invoke(self,action,values,table='users',row=None):
        context={'table':table,'action':action}
        if row:context.update(row_key=row['id'],row_revision=row['revision'])
        return self.rpc('invoke',{'protocol':1,'operation':action,'context':context,'values':values})
    def create_user(self,name,db=True):return self.invoke('user.create',{'username':name,'password':PASSWORD,'create_database':db})
    def create_db(self,name,username=None):
        values={'database':name}
        if username is not None:values['username']=username
        return self.invoke('database.create',values,'databases')
    def delete_db(self,name,confirm=True,row=None):return self.invoke('database.delete',{'confirm':confirm},'databases',row or self.find('databases',name))
    def connect(self,user,password,sql):
        # Test credentials also travel through stdin, not process arguments.
        args=['sh','-c','IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec "$@"','query','/usr/bin/mariadb','--no-defaults','--protocol=tcp','--host=127.0.0.1','--user='+user,'--batch','--skip-column-names','-e',sql]
        return self.run_cmd(args,body=password+'\n',check=False)

    def test_users_password_rotation_and_wildcard_host(self):
        name='quoted \' user界'
        self.assertTrue(self.create_user(name,False).get('success'))
        row=self.find('users',name);self.assertEqual(set(row['values']),{'username'})
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mysql.global_priv WHERE User="+self.literal(name)+" AND Host='%'"),'1')
        self.assertEqual(self.connect(name,PASSWORD,'SELECT 1').returncode,0)
        changed='changed test-only12!'
        self.assertTrue(self.invoke('password.change',{'password':changed},row=row).get('success'))
        self.assertNotEqual(self.connect(name,PASSWORD,'SELECT 1').returncode,0)
        self.assertEqual(self.connect(name,changed,'SELECT 1').returncode,0)
        self.assertTrue(self.invoke('user.delete',{},row=self.find('users',name)).get('success'))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM mysql.roles_mapping WHERE User='+self.literal(name)),'0')
        logs=self.run_cmd(['cat','/tmp/general.log']).stdout
        self.assertNotIn(PASSWORD,logs);self.assertNotIn(changed,logs)

    @staticmethod
    def literal(s):return "'"+s.replace('\\','\\\\').replace("'","''")+"'"
    @staticmethod
    def ident(s):return '`'+s.replace('`','``')+'`'

    def test_matching_database_grants_are_literal_and_data_survives_user_delete(self):
        name='grant_%'
        result=self.create_user(name);self.assertTrue(result.get('success'),result)
        row=self.find('users',name)
        self.assertEqual(self.connect(name,PASSWORD,'CREATE TABLE '+self.ident(name)+'.app_data(value INT); INSERT INTO '+self.ident(name)+'.app_data VALUES (42);').returncode,0)
        self.sql('CREATE DATABASE grant_ZZ; CREATE TABLE grant_ZZ.private(value INT)')
        self.assertNotEqual(self.connect(name,PASSWORD,'SELECT * FROM grant_ZZ.private').returncode,0)
        self.assertNotEqual(self.connect(name,PASSWORD,'SELECT * FROM mysql.global_priv').returncode,0)
        self.assertTrue(self.create_db('extra_%',name).get('success'))
        self.assertEqual(self.connect(name,PASSWORD,'CREATE TABLE `extra_%`.allowed(value INT)').returncode,0)
        self.assertTrue(self.delete_db('extra_%').get('success'))
        self.assertTrue(self.invoke('user.delete',{},row=row).get('success'))
        self.assertEqual(self.sql('SELECT value FROM '+self.ident(name)+'.app_data'),'42')
        self.assertTrue(self.delete_db(name).get('success'))

    def test_database_create_delete_system_protection_and_confirmation(self):
        result=self.create_db('db ` quoted界');self.assertTrue(result.get('success'),result)
        self.assertEqual(self.delete_db('db ` quoted界',False)['code'],'confirmation_required')
        self.assertTrue(self.delete_db('db ` quoted界').get('success'))
        for system in ['mysql','information_schema','performance_schema','sys']:
            row=self.find('databases',system)
            self.assertFalse(row['actions']['database.delete']['available'])
            self.assertEqual(self.delete_db(system,row=row)['code'],'operation_unavailable')
        root=self.find('users','root');self.assertFalse(root['actions']['user.delete']['available'])
        self.assertEqual(self.create_user('root',False)['code'],'validation_failed')

    def test_existing_objects_and_recreated_targets_are_read_only(self):
        self.sql("CREATE USER 'legacy'@'%'; CREATE DATABASE legacy_db")
        row=self.find('users','legacy');self.assertFalse(row['actions']['user.delete']['available'])
        row=self.find('databases','legacy_db');self.assertFalse(row['actions']['database.delete']['available'])
        self.assertTrue(self.create_user('recreated',False).get('success'));old=self.find('users','recreated')
        self.sql("DROP USER 'recreated'@'%'; CREATE USER 'recreated'@'%'")
        result=self.invoke('user.delete',{},row=old);self.assertEqual(result['code'],'stale_row')
        self.assertTrue(self.create_db('recreated_db').get('success'));old=self.find('databases','recreated_db')
        self.sql('DROP DATABASE recreated_db; CREATE DATABASE recreated_db')
        self.assertEqual(self.delete_db('recreated_db',row=old)['code'],'stale_row')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='recreated_db'"),'1')

    def test_duplicates_missing_accounts_and_invalid_inputs_preserve_data(self):
        self.assertTrue(self.create_user('duplicate').get('success'))
        self.assertEqual(self.create_user('duplicate')['code'],'account_exists')
        self.assertEqual(self.create_db('duplicate')['code'],'database_exists')
        self.assertEqual(self.create_db('missing_grantee','not-a-user')['code'],'account_not_found')
        self.assertEqual(self.create_db('mysql')['code'],'validation_failed')
        self.assertEqual(self.create_user('emoji😀',False)['code'],'validation_failed')
        self.assertEqual(self.invoke('user.create',{'username':'customhost','host':'localhost','password':PASSWORD,'create_database':False})['code'],'validation_failed')
        self.assertEqual(self.create_db('ac_rpc_reserved')['code'],'validation_failed')

    def test_pagination_and_direct_lookup(self):
        for i in range(5):self.assertTrue(self.create_user('page_%02d'%i,False).get('success'))
        ids=set();query={'limit':2}
        while True:
            page=self.rows('users',query);self.assertIn('rows',page);self.assertLessEqual(len(page['rows']),2)
            for row in page['rows']:self.assertNotIn(row['id'],ids);ids.add(row['id'])
            if not page.get('next_cursor'):break
            query={'limit':2,'cursor':page['next_cursor']}
        row=self.find('users','page_04')
        self.assertEqual(self.rows('users',{'row_key':row['id']})['rows'][0]['id'],row['id'])

    def test_active_connections_block_deletion(self):
        self.assertTrue(self.create_user('active_user').get('success'))
        args=['/usr/bin/mariadb','--no-defaults','--protocol=socket','--socket=/tmp/mariadb/mariadb.sock','--user=root','--skip-password','active_user','-e','SELECT SLEEP(30)']
        session=subprocess.Popen(self.cmd(args),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if self.sql("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE DB='active_user'")!='0':break
                time.sleep(.02)
            self.assertEqual(self.delete_db('active_user')['code'],'active_connections')
            self.assertIsNone(session.poll())
        finally:
            self.sql("SELECT CONCAT('KILL ',ID,';') FROM information_schema.PROCESSLIST WHERE DB='active_user'")
            # Terminate the test connection only, outside the adapter under test.
            ids=self.sql("SELECT ID FROM information_schema.PROCESSLIST WHERE DB='active_user'").splitlines()
            for pid in ids:self.sql('KILL '+pid)
            session.wait(timeout=10)
        self.assertTrue(self.delete_db('active_user').get('success'))

    def test_user_deletion_refuses_active_sessions(self):
        self.assertTrue(self.create_user('active_account',False).get('success'))
        args=['sh','-c','IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec /usr/bin/mariadb --no-defaults --protocol=tcp --host=127.0.0.1 --user=active_account -e "SELECT SLEEP(30)"']
        session=subprocess.Popen(self.cmd(args),stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
        session.stdin.write(PASSWORD+'\n');session.stdin.close()
        try:
            for _ in range(100):
                if self.sql("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE USER='active_account'")!='0':break
                time.sleep(.02)
            self.assertEqual(self.invoke('user.delete',{},row=self.find('users','active_account'))['code'],'active_connections')
            self.assertIsNone(session.poll())
        finally:
            ids=self.sql("SELECT ID FROM information_schema.PROCESSLIST WHERE USER='active_account'").splitlines()
            for pid in ids:self.sql('KILL '+pid)
            session.wait(timeout=10)
        self.assertTrue(self.invoke('user.delete',{},row=self.find('users','active_account')).get('success'))

    def injected_create(self,name,statement):
        # Inject a server-side exception at one DDL boundary; run real cleanup SQL.
        prefix="local p=require('angelbase.process');local old=p.capture;p.capture=function(a,b,c) if a[1]=='/usr/bin/env' then b=b:gsub("+json.dumps(statement)+",function(x) return x..\" SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=60007; \" end,1) end;return old(a,b,c) end;"
        return self.rpc('invoke',{'protocol':1,'operation':'user.create','context':{'table':'users','action':'user.create'},'values':{'username':name,'password':PASSWORD,'create_database':True}},prefix)

    def test_failure_cleanup_and_partial_creation_preserve_data(self):
        result=self.injected_create('cleanup_account','SET linked=1;')
        self.assertEqual(result['code'],'busy')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mysql.global_priv WHERE User='cleanup_account'"),'0')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='cleanup_account'"),'0')
        result=self.injected_create('partial_account','SET made_db=1;')
        self.assertEqual(result['code'],'execution_unknown')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='partial_account'"),'1')
        self.assertEqual(self.sql("SELECT JSON_VALUE(Priv,'$.account_locked') FROM mysql.global_priv WHERE User='partial_account'"),'1')
        self.assertTrue(self.delete_db('partial_account').get('success'))
        self.assertTrue(self.invoke('user.delete',{},row=self.find('users','partial_account')).get('success'))
        # Every generation role is privilege-free; its sole purpose is identity.
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mysql.global_priv WHERE User LIKE 'ac\\_rpc\\_%' AND COALESCE(JSON_VALUE(Priv,'$.access'),0)<>0"),'0')

    def test_replacement_after_sdk_row_resolution_is_rechecked_in_sql(self):
        self.assertTrue(self.create_user('late_replaced_user',False).get('success'))
        user=self.find('users','late_replaced_user')
        self.assertTrue(self.create_db('late_replaced_db').get('success'))
        db=self.find('databases','late_replaced_db')
        for table,action,row,values,ddl in [
            ('users','user.delete',user,{},"DROP USER 'late_replaced_user'@'%'; CREATE USER 'late_replaced_user'@'%';"),
            ('databases','database.delete',db,{'confirm':True},'DROP DATABASE late_replaced_db; CREATE DATABASE late_replaced_db;'),
        ]:
            # Interpose between the SDK row lookup and the helper's DDL guard.
            prefix="local p=require('angelbase.process');local old=p.capture;local fired=false;p.capture=function(a,b,c) if not fired and a[1]=='/usr/bin/env' and b:find('BEGIN NOT ATOMIC',1,true) then fired=true;assert(old(a,"+json.dumps(ddl)+",c)) end;return old(a,b,c) end;"
            result=self.rpc('invoke',{'protocol':1,'operation':action,'context':{'table':table,'action':action,'row_key':row['id'],'row_revision':row['revision']},'values':values},prefix)
            self.assertEqual(result['code'],'stale_row')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mysql.global_priv WHERE User='late_replaced_user' AND Host='%'"),'1')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='late_replaced_db'"),'1')
