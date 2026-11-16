"""MariaDB password RPC checks; real MariaDB 11.8 lifecycle tests are opt-in."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).parent
TREE = ROOT / 'catalog/mariadb'
LIB = ROOT / 'catalog/base-15-1-r5/rootfs/usr/local/share/angelcloud/lua'
SCRIPT = TREE / 'rootfs/usr/local/libexec/angelcloud-svc-rpc'
HELPER = TREE / 'rootfs/usr/local/libexec/angelcloud-mariadb-password'
DESC = TREE / 'rootfs/usr/local/share/angelcloud/mariadb/descriptor.json'


def native_hash(password):
    return '*' + hashlib.sha1(hashlib.sha1(password.encode()).digest()).hexdigest().upper()


class MariaDBManifestTest(unittest.TestCase):
    def test_password_only_descriptor_and_runtime(self):
        manifest = json.loads((TREE / 'runtime.json').read_text())
        self.assertEqual(manifest['runtime']['parent'], 'base-15-1-r5')
        self.assertIsNone(manifest['runtime']['required_envs'])
        self.assertIn('openssl', manifest['runtime']['packages'])
        self.assertEqual(manifest['runtime']['rpc'], '/usr/local/libexec/angelcloud-svc-rpc')
        op = json.loads(DESC.read_text())['operations']['admin.password']
        self.assertTrue(op['post_install'])
        self.assertEqual(set(op['fields']), {'password'})
        self.assertEqual(op['title'], 'Set admin password')
        self.assertIn('root administrator', op['description'])
        self.assertEqual(op['fields']['password']['type'], 'password_random')
        self.assertEqual(op['fields']['password']['random_length'], 20)
        profile = (TREE / 'rootfs/home/svc/.profile.d/mariadb.sh').read_text()
        self.assertIn('MYSQL_UNIX_PORT=/tmp/mariadb/mariadb.sock', profile)
        self.assertNotIn('PASSWORD', profile)
        self.assertNotIn('MYSQL_HOME', profile)

    def test_table_contract_and_fixed_wildcard_host(self):
        descriptor = json.loads(DESC.read_text())
        self.assertEqual(descriptor['table_order'], ['users', 'databases'])
        self.assertEqual(set(descriptor['tables']['users']['columns']), {'username'})
        self.assertEqual(set(descriptor['tables']['databases']['columns']), {'database'})
        for key, operation in descriptor['operations'].items():
            self.assertNotIn('host', operation.get('fields', {}))
            if key != 'admin.password':
                self.assertTrue(operation['hidden'])
                self.assertNotIn('post_install', operation)
        self.assertTrue(descriptor['operations']['user.create']['fields']['create_database']['default'])
        self.assertFalse(descriptor['operations']['database.delete']['fields']['confirm']['default'])
        manifest = json.loads((TREE / 'runtime.json').read_text())
        self.assertIn('/usr/local/share/angelcloud/mariadb/management.lua', [f['path'] for f in manifest['files']])

    @unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
    def test_same_action_before_and_after_setup_and_safe_diagnostics(self):
        with tempfile.TemporaryDirectory(prefix='acmdb-rpc-') as tmp:
            root = Path(tmp)
            (root / 'awaiting-setup').touch()
            source = SCRIPT.read_text().replace('/usr/local/share/angelcloud/mariadb/management.lua', str(TREE/'rootfs/usr/local/share/angelcloud/mariadb/management.lua')).split('\n', 1)[1].replace('/tmp/mariadb', str(root)).replace("descriptor='/usr/local/share/angelcloud/mariadb/descriptor.json'", 'descriptor=' + json.dumps(str(DESC)))
            for initial, phase, expected in [(True, None, None), (False, None, None), (False, 'local_auth', 'local_admin_unavailable'), (False, 'untrusted_diagnostic_canary', 'password_save_failed')]:
                if not initial:
                    (root / 'awaiting-setup').unlink(missing_ok=True)
                setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
                setup += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
                boundary = "if argv[1]=='/usr/local/bin/mariadb' then assert(input=='');return true end;assert(#argv==6);assert(argv[#argv]=='/usr/local/libexec/angelcloud-mariadb-password');assert(input==" + json.dumps("literal '\" $() password\n") + ');'
                if phase:
                    boundary += 'local f=assert(io.open(' + json.dumps(str(root / 'setup-phase')) + ",'w'));f:write(" + json.dumps(phase + '\n') + ');f:close();return false'
                else:
                    boundary += 'return true'
                setup += "package.preload['angelcloud.process']=function() return {run=function(argv,input) " + boundary + ' end} end; '
                setup += 'arg={"invoke"};assert(load(' + json.dumps(source) + '))()'
                body = json.dumps({'protocol': 1, 'operation': 'admin.password', 'values': {'password': "literal '\" $() password"}})
                result = subprocess.run(['lua', '-e', setup], input=body, text=True, capture_output=True)
                final = json.loads(result.stdout.splitlines()[-1])
                self.assertEqual(result.returncode == 0, expected is None, result.stderr)
                if expected:
                    self.assertEqual(final['code'], expected)
                else:
                    self.assertTrue(final['success'])
                self.assertNotIn('literal', result.stdout)
                self.assertNotIn('untrusted_diagnostic_canary', result.stdout)

    @unittest.skipUnless(shutil.which('openssl'), 'OpenSSL unavailable')
    def test_password_hash_is_not_plaintext_sql_and_hash_failures_clean_up(self):
        with tempfile.TemporaryDirectory(prefix='acmdb-hash-') as tmp:
            root = Path(tmp)
            tools = root / 'bin'; tools.mkdir()
            data = root / 'data'; (data / 'mysql/mysql').mkdir(parents=True)
            private = root / 'private'; private.mkdir()
            helper = root / 'password.sh'
            source = HELPER.read_text().replace('/srv/data', str(data)).replace('/tmp/mariadb', str(private)).replace('/usr/local/bin/mariadb', str(tools / 'mariadb'))
            helper.write_text(source)
            uid = tools / 'id'; uid.write_text('#!/bin/sh\ncase "$1" in -un) printf "mariadb\\n" ;; *) printf "1000\\n" ;; esac\n'); uid.chmod(0o755)
            sql = root / 'queries.sql'
            client = tools / 'mariadb'; client.write_text('#!/bin/sh\nfor arg do [ "$arg" != "-e" ] || exit 0; done\ncat > ' + shlex.quote(str(sql)) + '\n'); client.chmod(0o755)
            env = dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH'])
            password = "native-test '\" $() \\ unicode界12!"
            result = subprocess.run(['sh', str(helper)], input=password + '\n', text=True, capture_output=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(native_hash(password), sql.read_text())
            self.assertNotIn(password, sql.read_text() + result.stdout + result.stderr)
            self.assertEqual(list(private.glob('hash.*')), [])
            real_openssl = shlex.quote(shutil.which('openssl'))
            for failing in ('-binary', '-r'):
                tool = tools / 'openssl'; tool.write_text('#!/bin/sh\n[ "$3" != ' + shlex.quote(failing) + ' ] || exit 1\nexec ' + real_openssl + ' "$@"\n'); tool.chmod(0o755)
                sql.unlink(missing_ok=True)
                result = subprocess.run(['sh', str(helper)], input=password + '\n', text=True, capture_output=True, env=env, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(sql.exists())
                self.assertEqual(list(private.glob('hash.*')), [])
                tool.unlink()


@unittest.skipUnless(os.getenv('ANGELCLOUD_MARIADB_IMAGE') and shutil.which('docker'), 'Set ANGELCLOUD_MARIADB_IMAGE=mariadb:11.8 with a running Docker engine for native tests')
class MariaDBContainerTest(unittest.TestCase):
    def test_setup_rotation_and_legacy_upgrade_preserve_data_and_credentials(self):
        image = os.environ['ANGELCLOUD_MARIADB_IMAGE']
        with tempfile.TemporaryDirectory(prefix='acmdb-container-') as tmp:
            root = Path(tmp); root.chmod(0o755)
            for name, path in [('start.sh', TREE / 'rootfs/usr/local/bin/angelcloud-mariadb'), ('password.sh', HELPER), ('profile.sh', TREE / 'rootfs/home/svc/.profile.d/mariadb.sh')]:
                source = path.read_text().replace('/usr/local/libexec/mariadbd', '/usr/sbin/mariadbd').replace('/usr/local/bin/mariadb', '/usr/bin/mariadb').replace('--basedir=/usr/local', '--basedir=/usr')
                (root / name).write_text(source)
            cid = subprocess.check_output(['docker', 'run', '-d', '--rm', '--entrypoint', '/bin/sh', '--mount', 'type=bind,source=' + str(root) + ',target=/angel-tests,readonly', '--tmpfs', '/srv/data:uid=1000,gid=1000,mode=0700', '--tmpfs', '/tmp:mode=1777', image, '-c', 'getent passwd 1000 >/dev/null || useradd -u 1000 -M angelcloud; exec sleep infinity'], text=True).strip()
            def run(args, body=None, timeout=15, root_user=False):
                return subprocess.run(['docker', 'exec', '-i', '--user', '0' if root_user else '1000:1000', cid] + args, input=body, capture_output=True, text=True, timeout=timeout)
            def query(sql, password=None, host=None):
                args = ['mariadb', '--no-defaults', '--batch', '--skip-column-names', '--connect-timeout=2', '--user=root']
                if host:
                    args += ['--protocol=tcp', '--host=' + host, '--port=3306']
                else:
                    args += ['--protocol=socket', '--socket=/tmp/mariadb/mariadb.sock', '--skip-password']
                args += ['-e', sql]
                if password is not None:
                    return run(['sh', '-c', 'IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec "$@"', 'query'] + args, password + '\n')
                return run(args)
            def start():
                result = subprocess.run(['docker', 'exec', '-d', '--user', '1000:1000', cid, 'sh', '-c', 'echo $$ > /tmp/service-entry.pid; exec sh /angel-tests/start.sh > /tmp/service.log 2>&1'], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            def wait_ready():
                for _ in range(150):
                    if query('SELECT 1').returncode == 0: return
                    time.sleep(0.2)
                self.fail('Server did not become ready:\n' + run(['tail', '-n', '35', '/tmp/service.log']).stdout)
            try:
                start()
                for _ in range(100):
                    if run(['test', '-f', '/tmp/mariadb/awaiting-setup']).returncode == 0: break
                    time.sleep(0.05)
                else: self.fail('Entrypoint did not wait for setup')
                password = "test-only '\" $() \\ first12!"
                self.assertNotEqual(query('SELECT 1', password, '127.0.0.1').returncode, 0, 'TCP exposed before setup')
                result = run(['sh', '/angel-tests/password.sh'], password + '\n', timeout=150)
                self.assertEqual(result.returncode, 0, result.stderr + '\n' + run(['cat', '/tmp/mariadb/setup-phase']).stdout)
                wait_ready()
                address = subprocess.check_output(['docker', 'inspect', '--format', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', cid], text=True).strip()
                for host in ('127.0.0.1', address):
                    self.assertEqual(query('SELECT 1', password, host).returncode, 0)
                    self.assertNotEqual(query('SELECT 1', '', host).returncode, 0)
                    self.assertNotEqual(query('SELECT 1', 'wrong-test-password', host).returncode, 0)
                self.assertEqual(query('SELECT CURRENT_USER()').stdout.strip(), 'root@localhost')
                self.assertEqual(query('CREATE DATABASE app; CREATE TABLE app.state(value VARCHAR(40)); INSERT INTO app.state VALUES (\'keep me\')').returncode, 0)
                self.assertEqual(query("SET GLOBAL general_log_file='/srv/data/mysql/general.log'; SET GLOBAL general_log=1").returncode, 0)
                before = run(['cat', '/tmp/service-entry.pid']).stdout.strip()
                changed = "changed-test '\" $() \\ next34!"
                result = run(['sh', '/angel-tests/password.sh'], changed + '\n', timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(run(['cat', '/tmp/service-entry.pid']).stdout.strip(), before)
                for host in ('127.0.0.1', address):
                    self.assertEqual(query('SELECT 1', changed, host).returncode, 0)
                    self.assertNotEqual(query('SELECT 1', password, host).returncode, 0)
                self.assertEqual(query('SELECT value FROM app.state').stdout.strip(), 'keep me')
                self.assertEqual(query("SELECT COUNT(*) FROM mysql.user WHERE User='root' AND authentication_string='" + native_hash(changed) + "'").stdout.strip(), '2')
                # Reproduce old runtime auth: password-only local root plus an empty
                # legacy loopback account. Startup must preserve the real password
                # and close the empty-account loophole while enabling local RPC.
                legacy = "CREATE USER 'root'@'127.0.0.1' IDENTIFIED BY ''; GRANT ALL ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION; ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING '" + native_hash(changed) + "';"
                library = query("SELECT COALESCE(PLUGIN_LIBRARY,'') FROM information_schema.plugins WHERE PLUGIN_NAME='unix_socket'").stdout.strip()
                if library:
                    # Old normal-auth installations may not have loaded auth_socket.
                    legacy += " UNINSTALL SONAME 'auth_socket';"
                self.assertEqual(query(legacy).returncode, 0)
                self.assertNotEqual(query('SELECT 1').returncode, 0)
                self.assertEqual(run(['sh', '-c', 'kill -TERM "$(cat /tmp/service-entry.pid)"']).returncode, 0)
                for _ in range(100):
                    if run(['test', '-f', '/tmp/mariadb/mariadb.pid']).returncode != 0: break
                    time.sleep(0.1)
                start(); wait_ready()
                for host in ('127.0.0.1', address):
                    self.assertEqual(query('SELECT 1', changed, host).returncode, 0)
                    self.assertNotEqual(query('SELECT 1', password, host).returncode, 0)
                    self.assertNotEqual(query('SELECT 1', '', host).returncode, 0)
                self.assertEqual(query('SELECT value FROM app.state').stdout.strip(), 'keep me')
                logged = run(['cat', '/srv/data/mysql/general.log']).stdout + run(['cat', '/tmp/service.log']).stdout
                self.assertNotIn(password, logged)
                self.assertNotIn(changed, logged)
                self.assertEqual(run(['sh', '-c', 'find /tmp/mariadb -name "hash.*" | wc -l']).stdout.strip(), '0')
            finally:
                subprocess.run(['docker', 'rm', '-f', cid], capture_output=True, timeout=30)


if __name__ == '__main__': unittest.main()
