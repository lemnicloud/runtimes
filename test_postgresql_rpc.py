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

ROOT = Path(__file__).parent
TREE = ROOT / 'catalog/postgresql'
LIB = ROOT / 'catalog/base-15-1-r3/rootfs/usr/local/share/angelcloud/lua'
SCRIPT = TREE / 'rootfs/usr/local/libexec/angelcloud-svc-rpc'
DESC = TREE / 'rootfs/usr/local/share/angelcloud/postgresql/descriptor.json'


class PostgreSQLManifestTest(unittest.TestCase):
    def test_setup_descriptor_and_manifest(self):
        manifest = json.loads((TREE / 'runtime.json').read_text())
        self.assertEqual(manifest['runtime']['parent'], 'base-15-1-r3')
        self.assertIsNone(manifest['runtime']['required_envs'])
        self.assertEqual(manifest['runtime']['rpc'], '/usr/local/libexec/angelcloud-svc-rpc')
        files = {entry['path']: entry for entry in manifest['files']}
        self.assertEqual(files[manifest['runtime']['rpc']]['mode'], '0755')
        op = json.loads(DESC.read_text())['operations']['database.initialize']
        self.assertTrue(op['post_install'])
        self.assertEqual(op['fields']['username']['default'], 'postgres')
        self.assertEqual(op['fields']['username']['placeholder'], 'postgres')
        self.assertEqual(op['fields']['password']['type'], 'password_random')
        self.assertEqual(op['fields']['password']['random_length'], 20)

    @unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
    def test_adapter_default_literal_stdin_and_initialized_guard(self):
        with tempfile.TemporaryDirectory(prefix='acpg-rpc-') as tmp:
            root = Path(tmp)
            marker = root / 'awaiting-setup'
            marker.touch()
            source = SCRIPT.read_text().split('\n', 1)[1].replace('/tmp/postgres', str(root)).replace("descriptor='/usr/local/share/angelcloud/postgresql/descriptor.json'", 'descriptor=' + json.dumps(str(DESC)))
            for username in ('', 'owner\'"$()'):
                setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
                setup += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
                setup += "package.preload['angelcloud.process']=function() return {run=function(argv,input) assert(argv[1]=='/usr/bin/lockf'); assert(argv[#argv-1]=='/usr/local/libexec/angelcloud-postgres-init'); assert(argv[#argv]==" + json.dumps(username or 'postgres') + "); assert(input==\"literal '\\\" $() password\\n\"); return true end} end; "
                setup += 'arg={"invoke"}; assert(load(' + json.dumps(source) + '))()'
                body = json.dumps({'protocol': 1, 'operation': 'database.initialize', 'values': {'username': username, 'password': 'literal \'" $() password'}})
                env = dict(os.environ, PGDATA=str(root / 'pgdata'))
                result = subprocess.run(['lua', '-e', setup], input=body, text=True, capture_output=True, env=env)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertTrue(json.loads(result.stdout.splitlines()[-1])['success'])
                self.assertNotIn('literal', result.stdout)
            (root / 'pgdata').mkdir()
            (root / 'pgdata/PG_VERSION').write_text('18\n')
            result = subprocess.run(['lua', '-e', setup], input=body, text=True, capture_output=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['code'], 'already_initialized')

    @unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
    def test_failure_phases_are_actionable_and_untrusted_text_is_discarded(self):
        with tempfile.TemporaryDirectory(prefix='acpg-rpc-') as tmp:
            root = Path(tmp)
            (root / 'awaiting-setup').touch()
            source = SCRIPT.read_text().split('\n', 1)[1].replace('/tmp/postgres', str(root)).replace("descriptor='/usr/local/share/angelcloud/postgresql/descriptor.json'", 'descriptor=' + json.dumps(str(DESC)))
            for phase, code in [('launching', 'initializer_unavailable'), ('initdb', 'initialization_failed'), ('waiting_for_server', 'server_start_timeout'), ('untrusted_diagnostic_canary', 'initialization_failed')]:
                setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
                setup += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
                setup += "package.preload['angelcloud.process']=function() return {run=function() local f=assert(io.open(" + json.dumps(str(root / 'setup-phase')) + ",'w'));f:write(" + json.dumps(phase + '\n') + ");f:close();return false end} end; "
                setup += 'arg={"invoke"}; assert(load(' + json.dumps(source) + '))()'
                body = json.dumps({'protocol': 1, 'operation': 'database.initialize', 'values': {'password': 'password_secret_canary'}})
                result = subprocess.run(['lua', '-e', setup], input=body, text=True, capture_output=True, env=dict(os.environ, PGDATA=str(root / 'pgdata')))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(json.loads(result.stdout.splitlines()[-1])['code'], code)
                self.assertNotIn('password_secret_canary', result.stdout)
                self.assertNotIn('untrusted_diagnostic_canary', result.stdout)


@unittest.skipUnless(all(shutil.which(p) for p in ('initdb', 'postgres', 'psql', 'pg_ctl', 'pg_isready')) and os.getuid() != 0, 'Native non-root PostgreSQL tools unavailable')
class PostgreSQLLifecycleTest(unittest.TestCase):
    def test_wait_setup_socket_auth_restart_and_existing_data(self):
        with tempfile.TemporaryDirectory(prefix='acpg-', dir='/tmp') as tmp:
            root = Path(tmp)
            data, sock = root / 'data', root / 'socket'
            data.mkdir()
            tools = root / 'bin'
            tools.mkdir()
            # Only the UID guard is stubbed; initdb, server and clients are native.
            uid = tools / 'id'
            uid.write_text('#!/bin/sh\nprintf "1000\\n"\n')
            uid.chmod(0o755)
            for filename in ('rootfs/usr/local/bin/angelcloud-postgres', 'rootfs/usr/local/libexec/angelcloud-postgres-init', 'rootfs/home/svc/.profile.d/postgres.sh'):
                source = (TREE / filename).read_text().replace('/srv/data', str(data)).replace('/tmp/postgres', str(sock))
                (root / Path(filename).name).write_text(source)
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            env = dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH'], PGDATA=str(data / 'pgdata'), PORT=str(port))
            for key in ('PGHOST', 'PGHOSTADDR', 'PGUSER', 'PGPASSWORD', 'PGSERVICE', 'PGDATABASE', 'PGPORT', 'POSTGRES_USER', 'POSTGRES_PASSWORD'):
                env.pop(key, None)
            password = 'native-test \'" $() symbols12!'
            username = 'database-owner'
            init = ['sh', str(root / 'angelcloud-postgres-init'), username]
            query = ['psql', '-X', '-w', '-h', str(sock), '-p', str(port), '-U', username, '-d', 'postgres', '-Atc', 'select current_user']
            with (root / 'server.log').open('w') as log:
                server = subprocess.Popen(['sh', str(root / 'angelcloud-postgres')], env=env, stdout=log, stderr=log)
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
                    self.assertEqual(list(data.glob('pgdata.angelcloud-init.*')), [])
                    partial = tools / 'initdb'
                    partial.write_text('#!/bin/sh\nprintf "18\\n" > "$2/PG_VERSION"\nexit 1\n')
                    partial.chmod(0o755)
                    failed = subprocess.run(init, input=password + '\n', env=env, capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertFalse((data / 'pgdata/PG_VERSION').exists(), 'Partial initialization published')
                    self.assertEqual(list(data.glob('pgdata.angelcloud-init.*')), [])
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
                    self.assertEqual((data / 'pgdata/.angelcloud-user').read_text().strip(), username)
                    self.assertEqual(sock.stat().st_mode & 0o777, 0o700)
                    authed = dict(env, PGPASSWORD=password)
                    for host in (str(sock), '127.0.0.1'):
                        command = query.copy(); command[4] = host
                        result = subprocess.run(command, env=authed, capture_output=True, text=True, timeout=10)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout.strip(), username)
                        bad = subprocess.run(command, env=dict(env, PGPASSWORD='wrong-test-password'), capture_output=True, text=True, timeout=10)
                        self.assertNotEqual(bad.returncode, 0)
                    profile = '. "$1"; printf "%s|%s|%s" "$PGHOST" "$PGUSER" "$PGDATABASE"'
                    result = subprocess.run(['sh', '-c', profile, 'profile', str(root / 'postgres.sh')], env=env, capture_output=True, text=True)
                    self.assertEqual(result.stdout, f'{sock}|{username}|postgres')
                    # Reinvoking setup cannot replace or reset an existing database.
                    result = subprocess.run(init, input='replacement-password\n', env=env, capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    server.terminate(); server.wait(timeout=15)
                    server = subprocess.Popen(['sh', str(root / 'angelcloud-postgres')], env=env, stdout=log, stderr=log)
                    for _ in range(100):
                        ready = subprocess.run(['pg_isready', '-q', '-h', str(sock), '-p', str(port)], env=env, capture_output=True)
                        if ready.returncode == 0: break
                        time.sleep(0.05)
                    else: self.fail('Existing database did not restart')
                    self.assertFalse((sock / 'awaiting-setup').exists())
                    result = subprocess.run(query, env=authed, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                finally:
                    if server.poll() is None:
                        server.terminate()
                        try: server.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            subprocess.run(['pg_ctl', '-D', env['PGDATA'], '-m', 'immediate', 'stop'], capture_output=True)
                            server.kill(); server.wait()


if __name__ == '__main__': unittest.main()
