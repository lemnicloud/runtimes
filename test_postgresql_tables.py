"""Opt-in PostgreSQL 18 / real Lua-posix integration tests.

Build tests/postgresql-tables/Dockerfile, then set
ANGELCLOUD_POSTGRES_TABLES_IMAGE to that image. Only a fresh disposable container
is touched; no external database or service credentials are used.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest

from runtime_test_support import lua_sdk_path

ROOT = Path(__file__).resolve().parent
IMAGE = os.environ.get('ANGELCLOUD_POSTGRES_TABLES_IMAGE')
PASSWORD = 'test-only \'" \\ $() symbols12!'


@unittest.skipUnless(IMAGE and shutil.which('docker'), 'Opt-in PostgreSQL 18 table test image not configured')
class PostgreSQLTablesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.container = subprocess.check_output(['docker', 'run', '-d', '--rm', '--entrypoint', 'sleep', '--tmpfs', '/srv/data:uid=1000,gid=1000', '--tmpfs', '/tmp:mode=1777', '-v', f'{ROOT}:/angel-src:ro', IMAGE, 'infinity'], text=True).strip()
        cls.addClassCleanup(subprocess.run, ['docker', 'rm', '-f', cls.container], capture_output=True)
        sdk = f"/angel-src/{lua_sdk_path('postgresql').relative_to(ROOT)}"
        cls.shell('''
mkdir -p /usr/local/share/angelcloud /tmp/postgres
chown 1000:1000 /tmp/postgres
ln -sfn "$1" /usr/local/share/angelcloud/lua
ln -sfn /angel-src/catalog/postgresql/rootfs/usr/local/share/angelcloud/postgresql /usr/local/share/angelcloud/postgresql
ln -sfn /usr/lib/postgresql/18/bin/psql /usr/local/bin/psql
ln -sfn /usr/lib/postgresql/18/bin/pg_isready /usr/local/bin/pg_isready
''', sdk, root=True)
        cls.shell("/usr/lib/postgresql/18/bin/initdb -D /srv/data/pgdata -U postgres --auth-local=trust --auth-host=scram-sha-256 --no-locale -E UTF8 >/tmp/init.log && /usr/lib/postgresql/18/bin/pg_ctl -D /srv/data/pgdata -l /tmp/server.log -o '-k /tmp/postgres -c log_statement=all' start")

    @classmethod
    def command(cls, *args, root=False):
        return ['docker', 'exec', '-i', '-u', '0' if root else '1000', cls.container, *args]

    @classmethod
    def shell(cls, code, *args, root=False):
        subprocess.run(cls.command('sh', '-ec', code, 'setup', *args, root=root),
                       check=True, capture_output=True, text=True, timeout=60)

    @classmethod
    def sql(cls, sql, database='postgres'):
        return subprocess.check_output(cls.command('/usr/local/bin/psql', '-X', '-w', '-h', '/tmp/postgres', '-U', 'postgres', '-d', database, '-At', '-v', 'ON_ERROR_STOP=1', '-c', sql), text=True, timeout=15).strip()

    @classmethod
    def lua_command(cls, method, prefix=''):
        source = '/angel-src/catalog/postgresql/rootfs/usr/local/libexec/angelcloud-svc-rpc'
        code = prefix + 'arg={' + json.dumps(method) + '}; dofile(' + json.dumps(source) + ')'
        return cls.command('env', 'PGDATA=/srv/data/pgdata', 'LUA_PATH=/usr/local/share/angelcloud/lua/?.lua;;', 'lua5.4', '-e', code)

    def rpc(self, method, request, prefix=''):
        result = subprocess.run(self.lua_command(method, prefix), input=json.dumps(request), capture_output=True, text=True, timeout=15)
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def create(self, name, database=False, prefix=''):
        return self.rpc('invoke', {'protocol': 1, 'operation': 'user.create', 'context': {'table': 'users', 'action': 'user.create'}, 'values': {'username': name, 'password': PASSWORD, 'create_database': database}}, prefix)

    def rows(self, query=None):
        return self.rpc('read', {'protocol': 1, 'table': 'users', 'query': query or {}})

    def context(self, name, action):
        oid = self.sql('SELECT oid FROM pg_roles WHERE rolname=' + self.literal(name))
        row = self.rows({'row_key': oid})['rows'][0]
        return {'table': 'users', 'action': action, 'row_key': row['id'], 'row_revision': row['revision']}

    def invoke(self, name, action, values=None, context=None):
        return self.rpc('invoke', {'protocol': 1, 'operation': action, 'values': values or {}, 'context': context or self.context(name, action)})

    @staticmethod
    def literal(value): return "'" + value.replace("'", "''") + "'"
    @staticmethod
    def ident(value): return '"' + value.replace('"', '""') + '"'

    def test_process_capture_is_bounded_and_handles_concurrent_stdin(self):
        code = "local p=require('angelcloud.process');local s=string.rep('x',65536);assert(p.capture({'/bin/cat'},s,65536)==s);assert(p.capture({'/bin/cat'},s,1024)==nil);assert(p.capture({'/bin/sh','-c','printf secret >&2;exit 1'},'',1024)==nil);print('capture verified')"
        result = subprocess.check_output(self.command('env', 'LUA_PATH=/usr/local/share/angelcloud/lua/?.lua;;', 'lua5.4', '-e', code), text=True, timeout=15)
        self.assertEqual(result.strip(), 'capture verified')

    def test_create_database_checkbox_and_quoted_identifiers(self):
        name = 'app " slash\\ 雪'
        self.assertTrue(self.create(name, True)['success'])
        self.assertEqual(self.sql('SELECT datdba=(SELECT oid FROM pg_roles WHERE rolname=' + self.literal(name) + ') FROM pg_database WHERE datname=' + self.literal(name)), 't')
        self.assertEqual(self.sql('SELECT rolcanlogin AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) AND rolpassword LIKE \'SCRAM-SHA-256$%\' FROM pg_authid WHERE rolname=' + self.literal(name)), 't')
        self.assertTrue(self.create('role_only', False)['success'])
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='role_only'"), '0')
        # Default is true even for a direct caller omitting the checkbox.
        result = self.rpc('invoke', {'protocol': 1, 'operation': 'user.create', 'context': {'table': 'users', 'action': 'user.create'}, 'values': {'username': 'default_database', 'password': PASSWORD}})
        self.assertTrue(result['success'])
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='default_database'"), '1')
        self.assertNotIn(PASSWORD, subprocess.check_output(self.command('cat', '/tmp/server.log'), text=True))

    def test_password_binding_and_stale_identity(self):
        name = 'pw " \\ 雪'
        self.assertTrue(self.create(name)['success'])
        context = self.context(name, 'password.change')
        changed = 'rotated test-only password12!'
        self.assertTrue(self.invoke(name, 'password.change', {'password': changed})['success'])
        tcp = self.command('env', 'PGPASSWORD=' + changed, '/usr/local/bin/psql', '-X', '-w', '-h', '127.0.0.1', '-U', name, '-d', 'postgres', '-Atc', 'select current_user')
        self.assertEqual(subprocess.check_output(tcp, text=True).strip(), name)
        self.assertEqual(self.invoke(name, 'password.change', {'username': 'postgres', 'password': PASSWORD})['code'], 'invalid_context')
        self.assertEqual(self.rpc('invoke', {'protocol': 1, 'operation': 'user.delete', 'values': {'username': name}})['code'], 'invalid_context')
        self.sql('ALTER ROLE ' + self.ident(name) + ' RENAME TO renamed_password_role; CREATE ROLE ' + self.ident(name) + ' LOGIN;')
        self.assertEqual(self.invoke(name, 'password.change', {'password': PASSWORD}, context)['code'], 'stale_row')

    def test_protection_dependencies_and_active_sessions(self):
        self.assertEqual(self.invoke('postgres', 'user.delete')['code'], 'operation_unavailable')
        self.assertTrue(self.create('owned_database', True)['success'])
        self.assertEqual(self.invoke('owned_database', 'user.delete')['code'], 'role_owns_database')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='owned_database'"), '1')
        self.sql('ALTER DATABASE owned_database OWNER TO postgres')
        self.assertTrue(self.invoke('owned_database', 'user.delete')['success'])
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='owned_database'"), '1')
        self.assertTrue(self.create('object_owner')['success'])
        self.sql('CREATE TABLE delete_dependency(value text); ALTER TABLE delete_dependency OWNER TO object_owner;')
        self.assertEqual(self.invoke('object_owner', 'user.delete')['code'], 'role_dependencies')
        self.assertEqual(self.sql('SELECT count(*) FROM delete_dependency'), '0')
        self.sql('ALTER TABLE delete_dependency OWNER TO postgres')
        self.assertTrue(self.invoke('object_owner', 'user.delete')['success'])
        self.assertTrue(self.create('grant_holder')['success'])
        self.sql('GRANT SELECT ON delete_dependency TO grant_holder')
        self.assertEqual(self.invoke('grant_holder', 'user.delete')['code'], 'role_dependencies')
        self.sql('REVOKE SELECT ON delete_dependency FROM grant_holder')
        self.assertTrue(self.invoke('grant_holder', 'user.delete')['success'])

        self.assertTrue(self.create('active_role')['success'])
        session = subprocess.Popen(self.command('/usr/local/bin/psql', '-h', '/tmp/postgres', '-U', 'active_role', '-d', 'postgres', '-c', 'SELECT pg_sleep(30)'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if self.sql("SELECT count(*) FROM pg_stat_activity WHERE usename='active_role'") != '0': break
                time.sleep(.02)
            self.assertEqual(self.invoke('active_role', 'user.delete')['code'], 'active_sessions')
            self.assertIsNone(session.poll(), 'Operation terminated a database session')
        finally:
            self.sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='active_role'")
            session.wait(timeout=10)
        self.assertTrue(self.invoke('active_role', 'user.delete')['success'])

    def test_bounded_pagination_direct_lookup_and_validation(self):
        self.sql(';'.join('CREATE ROLE page_%03d LOGIN' % n for n in range(105)))
        seen = set(); query = {'limit': 20}
        while True:
            page = self.rows(query)
            self.assertLessEqual(len(page['rows']), 20)
            for row in page['rows']:
                self.assertNotIn(row['id'], seen); seen.add(row['id'])
                self.assertEqual(set(row['values']), {'username', 'superuser'})
            if not page.get('next_cursor'): break
            query = {'limit': 20, 'cursor': page['next_cursor']}
        self.assertGreaterEqual(len(seen), 106)
        context = self.context('page_104', 'user.delete')
        self.assertEqual(self.rows({'row_key': context['row_key']})['rows'][0]['values']['username'], 'page_104')
        self.assertEqual(self.rows({'limit': 101})['type'], 'error')
        self.assertEqual(self.rows({'row_key': context['row_key'], 'cursor': 'x'})['type'], 'error')
        self.assertEqual(self.create('pg_reserved')['type'], 'error')
        self.assertEqual(self.create('é' * 32)['type'], 'error', '63 bytes, not characters')

    def test_compensation_preserves_existing_database_and_rolls_back_role(self):
        self.sql('CREATE DATABASE existing_database')
        self.assertEqual(self.create('existing_database', True)['code'], 'database_exists')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_roles WHERE rolname='existing_database'"), '0')
        # Inject command failures only; PostgreSQL executes the actual cleanup.
        prefix = "local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,...) for _,s in ipairs(a) do if s:match('^CREATE DATABASE ') then return nil end end return original(a,...) end;"
        self.assertEqual(self.create('db_fail_cleanup', True, prefix)['code'], 'database_create_failed')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_roles WHERE rolname='db_fail_cleanup'"), '0')
        prefix = "local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,...) for _,s in ipairs(a) do if s:match('^ALTER ROLE .* LOGIN;') then return nil end end return original(a,...) end;"
        self.assertEqual(self.create('login_fail_cleanup', True, prefix)['code'], 'execution_unknown')
        self.assertEqual(self.sql("SELECT rolcanlogin FROM pg_roles WHERE rolname='login_fail_cleanup'"), 'f')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='login_fail_cleanup'"), '1')
        # A failure assigning the password rolls the CREATE ROLE transaction back.
        prefix = "local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,input,...) for i,s in ipairs(a) do if s=='\\\\password' then a[i]='SELECT 1/0;' end end return original(a,input,...) end;"
        self.assertEqual(self.create('password_fail_rollback', False, prefix)['type'], 'error')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_roles WHERE rolname='password_fail_rollback'"), '0')

    def test_catalog_lock_blocks_rename_until_mutation_commits(self):
        self.assertTrue(self.create('race_target')['success'])
        context = self.context('race_target', 'password.change')
        prefix = "local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,...) for i,s in ipairs(a) do if s:match('^DO ') then table.insert(a,i+1,'SELECT pg_sleep(1);');table.insert(a,i+1,'-c');break end end return original(a,...) end;"
        change = subprocess.Popen(self.lua_command('invoke', prefix), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        change.stdin.write(json.dumps({'protocol': 1, 'operation': 'password.change', 'context': context, 'values': {'password': PASSWORD}}));change.stdin.close();change.stdin=None
        for _ in range(100):
            if self.sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event='PgSleep'") != '0': break
            time.sleep(.02)
        else: self.fail('Guarded mutation did not reach catalog-lock test barrier')
        rename = subprocess.Popen(self.command('/usr/local/bin/psql', '-h', '/tmp/postgres', '-U', 'postgres', '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-c', 'ALTER ROLE race_target RENAME TO race_renamed; CREATE ROLE race_target LOGIN;'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(.1)
        self.assertIsNone(rename.poll(), 'Rename bypassed the locked target catalog row')
        out, err = change.communicate(timeout=10)
        self.assertEqual(change.returncode, 0, out + err)
        _, diagnostic = rename.communicate(timeout=10)
        # PostgreSQL may reject the concurrent catalog update after waiting.
        # Both outcomes preserve the original mutation's locked target.
        if rename.returncode != 0:
            self.assertIn('tuple concurrently updated', diagnostic)
            self.sql('ALTER ROLE race_target RENAME TO race_renamed; CREATE ROLE race_target LOGIN;')
        self.assertEqual(self.invoke('race_target', 'password.change', {'password': PASSWORD}, context)['code'], 'stale_row')

    def db_create(self, name, owner=None, prefix=''):
        values={'database':name}
        if owner is not None: values['owner']=owner
        return self.rpc('invoke',{'protocol':1,'operation':'database.create','context':{'table':'databases','action':'database.create'},'values':values},prefix)

    def db_rows(self, query=None):
        return self.rpc('read',{'protocol':1,'table':'databases','query':query or {}})

    def db_context(self, name):
        oid=self.sql('SELECT oid FROM pg_database WHERE datname='+self.literal(name))
        row=self.db_rows({'row_key':oid})['rows'][0]
        return {'table':'databases','action':'database.delete','row_key':row['id'],'row_revision':row['revision']}

    def db_delete(self, name, confirm=True, context=None, prefix=''):
        return self.rpc('invoke',{'protocol':1,'operation':'database.delete','context':context or self.db_context(name),'values':{'confirm':confirm}},prefix)

    def test_database_list_create_delete_and_protected_targets(self):
        self.assertTrue(self.create('database_owner')['success'])
        name='database " slash\\ 雪'
        self.assertTrue(self.db_create(name,'database_owner')['success'])
        context=self.db_context(name)
        row=self.db_rows({'row_key':context['row_key']})['rows'][0]
        self.assertEqual(row['values'],{'database':name,'owner':'database_owner'})
        self.assertEqual(self.db_delete(name,False)['code'],'confirmation_required')
        self.assertEqual(self.sql('SELECT count(*) FROM pg_database WHERE datname='+self.literal(name)),'1')
        self.assertTrue(self.db_delete(name)['success'])
        self.assertEqual(self.sql('SELECT count(*) FROM pg_roles WHERE rolname=\'database_owner\''),'1')
        self.assertEqual(self.sql('SELECT count(*) FROM pg_database WHERE datname='+self.literal(name)),'0')
        for system in ['postgres','template0','template1']:
            self.assertEqual(self.db_delete(system)['code'],'operation_unavailable')
        self.assertTrue(self.db_create('default_owner')['success'])
        self.assertEqual(self.db_rows({'row_key':self.db_context('default_owner')['row_key']})['rows'][0]['values']['owner'],'postgres')
        self.assertEqual(self.db_create('default_owner')['code'],'database_exists')
        self.assertEqual(self.db_create('no_owner','missing-role')['code'],'owner_not_found')
        self.assertEqual(self.db_create('é'*32)['code'],'validation_failed')
        self.assertEqual(self.db_create('angelcloud_drop_reserved')['code'],'validation_failed')

    def test_database_stale_identity_and_active_connections(self):
        self.assertTrue(self.db_create('db_rename_target')['success'])
        context=self.db_context('db_rename_target')
        self.sql('ALTER DATABASE db_rename_target RENAME TO db_renamed_target')
        self.assertTrue(self.db_create('db_rename_target')['success'])
        self.assertEqual(self.db_delete('db_rename_target',context=context)['code'],'stale_row')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname IN ('db_rename_target','db_renamed_target')"),'2')
        session=subprocess.Popen(self.command('/usr/local/bin/psql','-h','/tmp/postgres','-U','postgres','-d','db_rename_target','-c','SELECT pg_sleep(30)'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if self.sql("SELECT count(*) FROM pg_stat_activity WHERE datname='db_rename_target'")!='0':break
                time.sleep(.02)
            self.assertEqual(self.db_delete('db_rename_target')['code'],'active_connections')
            self.assertIsNone(session.poll(),'Deletion terminated an active database session')
            self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='db_rename_target'"),'1')
        finally:
            self.sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='db_rename_target'")
            session.wait(timeout=10)
        self.assertTrue(self.db_delete('db_rename_target')['success'])

    def test_database_drop_failure_restores_name_and_preserves_replacements(self):
        self.assertTrue(self.db_create('db_drop_failure')['success'])
        self.sql('CREATE TABLE db_data_marker(value integer); INSERT INTO db_data_marker VALUES (42);','db_drop_failure')
        # Fail only top-level DROP; guarded rename and restoration execute in PG.
        prefix="local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,...) for _,s in ipairs(a) do if s:match('^DROP DATABASE ') then return '55006\\n' end end return original(a,...) end;"
        self.assertEqual(self.db_delete('db_drop_failure',prefix=prefix)['code'],'active_connections')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname='db_drop_failure'"),'1')
        self.assertEqual(self.sql('SELECT value FROM db_data_marker','db_drop_failure'),'42')
        # A same-named database appearing after staging is never the drop target.
        prefix="local p=require('angelcloud.process');local original=p.capture;local utility='/usr/local/bin/psql';p.capture=function(a,...) for _,s in ipairs(a) do if s:match('^DROP DATABASE ') then assert(original({utility,'-X','-w','-h','/tmp/postgres','-U','postgres','-d','postgres','-c','CREATE DATABASE db_drop_failure;'},'',1024)) end end return original(a,...) end;"
        original_oid=self.db_context('db_drop_failure')['row_key']
        self.assertTrue(self.db_delete('db_drop_failure',prefix=prefix)['success'])
        new_oid=self.db_context('db_drop_failure')['row_key']
        self.assertNotEqual(original_oid,new_oid)
        self.assertEqual(self.sql('SELECT count(*) FROM pg_database WHERE oid='+original_oid),'0')

    def test_database_pagination_and_direct_lookup(self):
        for i in range(5):self.assertTrue(self.db_create('db_page_%02d'%i)['success'])
        ids=set();query={'limit':2}
        while True:
            page=self.db_rows(query);self.assertLessEqual(len(page['rows']),2)
            for row in page['rows']:
                self.assertNotIn(row['id'],ids);ids.add(row['id'])
                self.assertEqual(set(row['values']),{'database','owner'})
            if not page.get('next_cursor'):break
            query={'limit':2,'cursor':page['next_cursor']}
        self.assertGreaterEqual(len(ids),8)
        context=self.db_context('db_page_04')
        self.assertEqual(self.db_rows({'row_key':context['row_key']})['rows'][0]['values']['database'],'db_page_04')

    def test_database_guard_rechecks_after_sdk_read(self):
        self.assertTrue(self.db_create('db_guard_race')['success'])
        context=self.db_context('db_guard_race')
        prefix="local p=require('angelcloud.process');local original=p.capture;local raced=false;p.capture=function(a,...) for _,s in ipairs(a) do if not raced and s:match('^DO ') then raced=true;assert(original({'/usr/local/bin/psql','-X','-w','-h','/tmp/postgres','-U','postgres','-d','postgres','-c','ALTER DATABASE db_guard_race RENAME TO db_guard_renamed;'},'',1024));assert(original({'/usr/local/bin/psql','-X','-w','-h','/tmp/postgres','-U','postgres','-d','postgres','-c','CREATE DATABASE db_guard_race;'},'',1024)) end end return original(a,...) end;"
        self.assertEqual(self.db_delete('db_guard_race',context=context,prefix=prefix)['code'],'stale_row')
        self.assertEqual(self.sql("SELECT count(*) FROM pg_database WHERE datname IN ('db_guard_race','db_guard_renamed')"),'2')

    def test_database_unknown_restoration_preserves_both_databases(self):
        self.assertTrue(self.db_create('db_restore_conflict')['success'])
        original_oid=self.db_context('db_restore_conflict')['row_key']
        prefix="local p=require('angelcloud.process');local original=p.capture;p.capture=function(a,...) for _,s in ipairs(a) do if s:match('^DROP DATABASE ') then assert(original({'/usr/local/bin/psql','-X','-w','-h','/tmp/postgres','-U','postgres','-d','postgres','-c','CREATE DATABASE db_restore_conflict;'},'',1024));return '55006\\n' end end return original(a,...) end;"
        self.assertEqual(self.db_delete('db_restore_conflict',prefix=prefix)['code'],'execution_unknown')
        self.assertEqual(self.sql('SELECT count(*) FROM pg_database WHERE oid='+original_oid),'1')
        self.assertNotEqual(self.db_context('db_restore_conflict')['row_key'],original_oid)
        row=self.db_rows({'row_key':original_oid})['rows'][0]
        self.assertTrue(row['values']['database'].startswith('angelcloud_drop_'))
        self.assertFalse(row['actions']['database.delete']['available'])

    def test_database_deletion_unblocks_owner_user_deletion(self):
        name='managed_database_owner'
        self.assertTrue(self.create(name,True)['success'])
        self.sql("CREATE TABLE app_data(value text); INSERT INTO app_data VALUES ('keep until confirmed');",name)
        self.assertEqual(self.invoke(name,'user.delete')['code'],'role_owns_database')
        self.assertTrue(self.db_delete(name)['success'])
        self.assertEqual(self.sql('SELECT count(*) FROM pg_database WHERE datname='+self.literal(name)),'0')
        self.assertEqual(self.sql('SELECT count(*) FROM pg_roles WHERE rolname='+self.literal(name)),'1')
        self.assertTrue(self.invoke(name,'user.delete')['success'])
