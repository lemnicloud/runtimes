"""PostgreSQL setup adapter and native lifecycle checks in isolated temporary data."""
import json
import os
import shlex
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

from tests.runtime_test_support import lua_sdk_path

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / 'catalog/postgresql'
LIB = lua_sdk_path('postgresql')
SCRIPT = TREE / 'rootfs/usr/local/libexec/angelbase-svc-rpc'
DESC = TREE / 'rootfs/usr/local/share/angelbase/postgresql/descriptor.json'


class PostgreSQLManifestTest(unittest.TestCase):
    def test_setup_descriptor_and_manifest(self):
        manifest = json.loads((TREE / 'runtime.json').read_text())
        self.assertIsNone(manifest['runtime']['required_envs'])
        self.assertTrue(any('rpc.read_table' in test and '.capture' in test for test in manifest['runtime']['smoke_tests']))
        create = json.loads(DESC.read_text())['operations']['user.create']
        self.assertTrue(create['hidden'])
        self.assertEqual(create['fields']['create_database'], {'type': 'boolean', 'label': 'Create matching database', 'description': 'Create a database with the same name, owned by this user.', 'default': True})
        self.assertEqual(create['fields']['superuser']['default'], False)
        self.assertEqual(create['field_order'], ['username', 'password', 'create_database', 'superuser'])
        self.assertEqual(manifest['runtime']['rpc'], '/usr/local/libexec/angelbase-svc-rpc')
        files = {entry['path']: entry for entry in manifest['files']}
        self.assertEqual(files[manifest['runtime']['rpc']]['mode'], '0755')
        op = json.loads(DESC.read_text())['operations']['admin.password']
        self.assertTrue(op['post_install'])
        self.assertEqual(set(op['fields']), {'password'})
        self.assertEqual(op['title'], 'Set admin password')
        self.assertEqual(op['fields']['password']['type'], 'password_random')
        self.assertEqual(op['fields']['password']['random_length'], 20)
        descriptor=json.loads(DESC.read_text())
        self.assertEqual(descriptor['tables']['databases']['column_order'], ['database','owner'])
        self.assertTrue(descriptor['operations']['database.create']['hidden'])
        self.assertTrue(descriptor['operations']['database.delete']['hidden'])
        self.assertTrue(descriptor['operations']['database.delete']['destructive'])
        self.assertFalse(descriptor['operations']['database.delete']['fields']['confirm']['default'])
        self.assertIn('/usr/local/share/angelbase/postgresql/databases.lua',files)


    @unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
    def test_password_action_works_before_and_after_initialization(self):
        with tempfile.TemporaryDirectory(prefix='acpg-rpc-') as tmp:
            root = Path(tmp)
            (root / 'awaiting-setup').touch()
            source = SCRIPT.read_text().replace('/usr/local/share/angelbase/postgresql/databases.lua', str(TREE / 'rootfs/usr/local/share/angelbase/postgresql/databases.lua')).replace('/usr/local/share/angelbase/postgresql/users.lua', str(TREE / 'rootfs/usr/local/share/angelbase/postgresql/users.lua')).split('\n', 1)[1].replace('/tmp/postgres', str(root)).replace("descriptor='/usr/local/share/angelbase/postgresql/descriptor.json'", 'descriptor=' + json.dumps(str(DESC)))
            setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
            setup += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
            setup += "package.preload['angelbase.process']=function() return {run=function(argv,input) if argv[1]=='/usr/local/bin/pg_isready' then assert(input=='');return true end; assert(argv[1]=='/usr/bin/lockf'); assert(#argv==6); assert(argv[#argv]=='/usr/local/libexec/angelbase-postgres-init'); assert(input==" + json.dumps('literal \'" $() password\n') + "); return true end} end; "
            body = json.dumps({'protocol': 1, 'operation': 'admin.password', 'values': {'password': 'literal \'" $() password'}})
            env = dict(os.environ, PGDATA=str(root / 'pgdata'))
            for initialized in (False, True):
                if initialized:
                    (root / 'pgdata').mkdir()
                    (root / 'pgdata/PG_VERSION').write_text('18\n')
                    (root / 'awaiting-setup').unlink()
                invoke = setup + 'arg={"invoke"}; assert(load(' + json.dumps(source) + '))()'
                result = subprocess.run(['lua', '-e', invoke], input=body, text=True, capture_output=True, env=env)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertTrue(json.loads(result.stdout.splitlines()[-1])['success'])
                self.assertNotIn('literal', result.stdout)
                inspect = setup + 'arg={"inspect"}; assert(load(' + json.dumps(source) + '))()'
                result = subprocess.run(['lua', '-e', inspect], text=True, capture_output=True, env=env)
                self.assertTrue(json.loads(result.stdout)['operations']['admin.password']['available'])
            # Removed username customization is rejected even for direct callers.
            bad = json.dumps({'protocol': 1, 'operation': 'admin.password', 'values': {'username': 'custom', 'password': 'not-executed-password'}})
            result = subprocess.run(['lua', '-e', invoke], input=bad, text=True, capture_output=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['code'], 'validation_failed')

    @unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
    def test_failure_phases_are_actionable_and_untrusted_text_is_discarded(self):
        with tempfile.TemporaryDirectory(prefix='acpg-rpc-') as tmp:
            root = Path(tmp)
            (root / 'awaiting-setup').touch()
            source = SCRIPT.read_text().replace('/usr/local/share/angelbase/postgresql/databases.lua', str(TREE / 'rootfs/usr/local/share/angelbase/postgresql/databases.lua')).replace('/usr/local/share/angelbase/postgresql/users.lua', str(TREE / 'rootfs/usr/local/share/angelbase/postgresql/users.lua')).split('\n', 1)[1].replace('/tmp/postgres', str(root)).replace("descriptor='/usr/local/share/angelbase/postgresql/descriptor.json'", 'descriptor=' + json.dumps(str(DESC)))
            for phase, code in [('launching', 'initializer_unavailable'), ('initdb', 'initialization_failed'), ('waiting_for_server', 'server_start_timeout'), ('untrusted_diagnostic_canary', 'password_save_failed')]:
                setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
                setup += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
                setup += "package.preload['angelbase.process']=function() return {run=function() local f=assert(io.open(" + json.dumps(str(root / 'setup-phase')) + ",'w'));f:write(" + json.dumps(phase + '\n') + ");f:close();return false end} end; "
                setup += 'arg={"invoke"}; assert(load(' + json.dumps(source) + '))()'
                body = json.dumps({'protocol': 1, 'operation': 'admin.password', 'values': {'password': 'password_secret_canary'}})
                result = subprocess.run(['lua', '-e', setup], input=body, text=True, capture_output=True, env=dict(os.environ, PGDATA=str(root / 'pgdata')))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(json.loads(result.stdout.splitlines()[-1])['code'], code)
                self.assertNotIn('password_secret_canary', result.stdout)
                self.assertNotIn('untrusted_diagnostic_canary', result.stdout)


@unittest.skipUnless(all(shutil.which(p) for p in ('initdb', 'postgres', 'psql', 'pg_ctl', 'pg_isready')) and os.getuid() != 0, 'Native non-root PostgreSQL tools unavailable')
class PostgreSQLLifecycleTest(unittest.TestCase):
    def test_setup_rotation_and_restart_preserve_data_and_tcp_auth(self):
        with tempfile.TemporaryDirectory(prefix='acpg-', dir='/tmp') as tmp:
            root = Path(tmp)
            data, sock = root / 'data', root / 'socket'
            data.mkdir()
            tools = root / 'bin'
            tools.mkdir()
            # Only the UID guard is stubbed; initdb, server and clients are native.
            uid = tools / 'id'
            uid.write_text('#!/bin/sh\ncase "$1" in -un) exec /usr/bin/id -un ;; *) printf "1000\\n" ;; esac\n')
            uid.chmod(0o755)
            for filename in ('rootfs/usr/local/bin/angelbase-postgres', 'rootfs/usr/local/libexec/angelbase-postgres-init', 'rootfs/home/svc/.profile.d/postgres.sh'):
                # The setup directory is /tmp/postgres; the server socket lives in /tmp.
                source = (TREE / filename).read_text().replace('/srv/data', str(data)).replace('unix_socket_directories=/tmp', f'unix_socket_directories={sock}').replace('-h /tmp ', f'-h {sock} ').replace('/tmp/postgres', str(sock))
                (root / Path(filename).name).write_text(source)
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            # LC_ALL=C: an unset or partial locale makes Homebrew postgres abort
            # startup ("postmaster became multithreaded") on macOS.
            env = dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH'], PGDATA=str(data / 'pgdata'), PORT=str(port), LC_ALL='C')
            for key in ('PGHOST', 'PGHOSTADDR', 'PGUSER', 'PGPASSWORD', 'PGSERVICE', 'PGDATABASE', 'PGPORT', 'POSTGRES_USER', 'POSTGRES_PASSWORD'):
                env.pop(key, None)
            password = 'native-test \'" $() symbols12!'
            username = 'postgres'
            init = ['sh', str(root / 'angelbase-postgres-init')]
            query = ['psql', '-X', '-w', '-h', str(sock), '-p', str(port), '-U', username, '-d', 'postgres', '-Atc', 'select current_user']
            with (root / 'server.log').open('w') as log:
                server = subprocess.Popen(['sh', str(root / 'angelbase-postgres')], env=env, stdout=log, stderr=log)
                try:
                    for _ in range(100):
                        if (sock / 'awaiting-setup').exists(): break
                        self.assertIsNone(server.poll(), 'Waiting entrypoint exited')
                        time.sleep(0.02)
                    else: self.fail('Entrypoint did not reach setup wait')
                    self.assertFalse((data / 'pgdata/PG_VERSION').exists())
                    with socket.socket() as connection:
                        self.assertNotEqual(connection.connect_ex(('127.0.0.1', port)), 0, 'TCP exposed before setup')
                    # A failed initialization must not publish a partial cluster.
                    failed = subprocess.run(init, input='\n', env=env, capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertEqual((sock / 'setup-phase').read_text().strip(), 'password_input')
                    self.assertFalse((data / 'pgdata/PG_VERSION').exists())
                    self.assertEqual(list(data.glob('pgdata.angelbase-init.*')), [])
                    partial = tools / 'initdb'
                    partial.write_text('#!/bin/sh\nprintf "18\\n" > "$2/PG_VERSION"\nexit 1\n')
                    partial.chmod(0o755)
                    failed = subprocess.run(init, input=password + '\n', env=env, capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertFalse((data / 'pgdata/PG_VERSION').exists(), 'Partial initialization published')
                    self.assertEqual(list(data.glob('pgdata.angelbase-init.*')), [])
                    self.assertEqual(list(sock.glob('initdb.*')), [], 'Password FIFO or writer leaked after failure')
                    self.assertEqual((sock / 'setup-phase').read_text().strip(), 'initdb')
                    partial.unlink()
                    # Reject the old /dev/stdin path, even on a host that has it.
                    # This guarantees the real initdb receives a private named pipe.
                    native = shlex.quote(shutil.which('initdb'))
                    partial.write_text('#!/bin/sh\nfor arg do\ncase "$arg" in --pwfile=*) fifo=${arg#--pwfile=} ;; esac\ndone\n[ -p "$fifo" ] || exit 90\nexec ' + native + ' "$@"\n')
                    partial.chmod(0o755)
                    result = subprocess.run(init, input=password + '\n', env=env, capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertNotIn(password, result.stdout + result.stderr)
                    self.assertEqual(list(sock.glob('initdb.*')), [], 'Password FIFO leaked after success')
                    self.assertEqual((sock / 'setup-phase').read_text().strip(), 'ready')
                    self.assertEqual(sock.stat().st_mode & 0o777, 0o700)
                    authed = dict(env, PGPASSWORD=password)
                    for host in (str(sock), '127.0.0.1'):
                        command = query.copy(); command[4] = host
                        result = subprocess.run(command, env=authed, capture_output=True, text=True, timeout=10)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout.strip(), username)
                        bad = subprocess.run(command, env=dict(env, PGPASSWORD='wrong-test-password'), capture_output=True, text=True, timeout=10)
                        self.assertEqual(bad.returncode == 0, host == str(sock), 'Only the private socket uses peer authentication')
                    profile = '. "$1"; printf "%s|%s|%s|%s" "$PGHOST" "$PGPORT" "$PGUSER" "$PGDATABASE"'
                    result = subprocess.run(['sh', '-c', profile, 'profile', str(root / 'postgres.sh')], env=env, capture_output=True, text=True)
                    # PGHOST stays unset: the socket directory is the client default (/tmp).
                    self.assertEqual(result.stdout, f'|{port}|{username}|postgres')
                    # Preserve real application data across password rotation and restart.
                    payload = query.copy(); payload[-1] = "CREATE TABLE app_state(value text); INSERT INTO app_state VALUES ('keep me')"
                    self.assertEqual(subprocess.run(payload, env=authed, capture_output=True).returncode, 0)
                    # Log every statement to verify plaintext credentials never become SQL.
                    logging = query.copy(); logging[-1] = "ALTER SYSTEM SET log_statement = 'all';"
                    self.assertEqual(subprocess.run(logging, env=env, capture_output=True).returncode, 0)
                    logging[-1] = 'SELECT pg_reload_conf()'
                    subprocess.run(logging, env=env, capture_output=True, check=True)
                    changed = "rotated-test \'\" $() \\ symbols34!"
                    result = subprocess.run(init, input=changed + '\n', env=env, capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertNotIn(changed, result.stdout + result.stderr)
                    tcp = query.copy(); tcp[4] = '127.0.0.1'
                    self.assertNotEqual(subprocess.run(tcp, env=authed, capture_output=True).returncode, 0, 'Old password still authenticates')
                    authed = dict(env, PGPASSWORD=changed)
                    self.assertEqual(subprocess.run(tcp, env=authed, capture_output=True).returncode, 0, 'New password does not authenticate')
                    payload[-1] = 'SELECT value FROM app_state'
                    self.assertEqual(subprocess.run(payload, env=env, capture_output=True, text=True).stdout.strip(), 'keep me')
                    server.terminate(); server.wait(timeout=15)
                    # Simulate an existing SCRAM-only cluster from the previous runtime.
                    # Startup must add local management access without losing its rules.
                    for config in ('pg_hba.conf', 'pg_ident.conf'):
                        path = data / 'pgdata' / config
                        original = path.read_text().split('# END angelbase local administrator\n', 1)[1]
                        path.write_text('# legacy custom configuration preserved\n' + original)
                    server = subprocess.Popen(['sh', str(root / 'angelbase-postgres')], env=env, stdout=log, stderr=log)
                    for _ in range(100):
                        ready = subprocess.run(['pg_isready', '-q', '-h', str(sock), '-p', str(port)], env=env, capture_output=True)
                        if ready.returncode == 0: break
                        time.sleep(0.05)
                    else: self.fail('Existing database did not restart')
                    self.assertFalse((sock / 'awaiting-setup').exists())
                    result = subprocess.run(query, env=authed, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((data / 'pgdata/pg_hba.conf').read_text().count('# BEGIN angelbase local administrator'), 1)
                    self.assertIn('# legacy custom configuration preserved', (data / 'pgdata/pg_hba.conf').read_text())
                    self.assertIn('# legacy custom configuration preserved', (data / 'pgdata/pg_ident.conf').read_text())
                    self.assertEqual(subprocess.run(tcp, env=authed, capture_output=True).returncode, 0)
                    self.assertNotEqual(subprocess.run(tcp, env=dict(env, PGPASSWORD=password), capture_output=True).returncode, 0)
                    self.assertEqual(subprocess.run(payload, env=env, capture_output=True, text=True).stdout.strip(), 'keep me')
                finally:
                    if server.poll() is None:
                        server.terminate()
                        try: server.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            subprocess.run(['pg_ctl', '-D', env['PGDATA'], '-m', 'immediate', 'stop'], capture_output=True)
                            server.kill(); server.wait()
            self.assertNotIn(password, (root / 'server.log').read_text())
            self.assertNotIn(changed, (root / 'server.log').read_text())


if __name__ == '__main__': unittest.main()
