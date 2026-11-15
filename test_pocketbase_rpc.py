"""Exercise the PocketBase adapter and the installed CLI using isolated data."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).parent
TREE = ROOT / 'catalog/pocketbase'
SCRIPT = TREE / 'rootfs/usr/local/libexec/angelcloud-svc-rpc'
LIB = ROOT / 'catalog/base-15-1-r5/rootfs/usr/local/share/angelcloud/lua'


class PocketBaseManifestTest(unittest.TestCase):
    def test_libexec_path_and_create_only_descriptor(self):
        manifest = json.loads((TREE / 'runtime.json').read_text())
        self.assertEqual(manifest['runtime']['parent'], 'base-15-1-r5')
        self.assertEqual(manifest['runtime']['rpc'], '/usr/local/libexec/angelcloud-svc-rpc')
        files = {entry['path']: entry for entry in manifest['files']}
        self.assertEqual(files[manifest['runtime']['rpc']]['mode'], '0755')
        self.assertNotIn('/usr/local/bin/angelcloud-svc-rpc', files)
        self.assertFalse(any('angelcloud.pb.js' in path for path in files))
        descriptor = json.loads((TREE / 'rootfs/usr/local/share/angelcloud/pocketbase/descriptor.json').read_text())
        self.assertEqual(set(descriptor['operations']), {'superuser.create'})
        self.assertTrue(descriptor['operations']['superuser.create']['post_install'])

    @unittest.skipUnless(shutil.which('lua'), 'Lua interpreter unavailable')
    def test_adapter_preserves_literal_arguments_and_handles_cli_failure(self):
        password = "literal '\" $() \\ newline\n"
        values = {'email': 'owner@example.com', 'password': password}
        for success in (True, False):
            # Exercise the shipped handler, substituting only its process boundary.
            # Encode test values into Lua via the vendored JSON decoder.
            setup = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
            setup += 'local json=require("vendor.dkjson"); local values=json.decode(' + json.dumps(json.dumps(values)) + '); '
            setup += "package.preload['angelcloud.rpc']=function() return {progress=function() end,success=function(m) return {success=true,message=m} end,failure=function(c,m) return {success=false,code=c,message=m} end,main=function(options) local r=options.invoke['superuser.create'](values); print(json.encode(r)) end} end; "
            setup += "package.preload['angelcloud.process']=function() return {run=function(argv,input) assert(argv[1]=='/usr/local/bin/pocketbase'); assert(argv[#argv-4]=='superuser'); assert(argv[#argv-3]=='create'); assert(argv[#argv-2]=='--'); assert(argv[#argv-1]==values.email); assert(argv[#argv]==values.password); assert(input==''); return " + str(success).lower() + " end} end; "
            setup += 'dofile(' + json.dumps(str(SCRIPT)) + ')'
            result = subprocess.run(['lua', '-e', setup], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            response = json.loads(result.stdout)
            self.assertEqual(response['success'], success)
            if not success:
                self.assertEqual(response['code'], 'create_failed')
            self.assertNotIn(password, result.stdout)


    @unittest.skipUnless(shutil.which('lua'), 'Lua interpreter unavailable')
    def test_current_sdk_accepts_generated_password_through_real_adapter(self):
        descriptor = TREE / 'rootfs/usr/local/share/angelcloud/pocketbase/descriptor.json'
        source = SCRIPT.read_text().split('\n', 1)[1].replace("descriptor='/usr/local/share/angelcloud/pocketbase/descriptor.json'", 'descriptor=' + json.dumps(str(descriptor)))
        script = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
        script += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
        script += "package.preload['angelcloud.process']=function() return {run=function(argv,input) assert(argv[#argv-3]=='create'); assert(input==''); return true end} end; "
        script += 'arg={"invoke"}; assert(load(' + json.dumps(source) + '))()'
        body = json.dumps({'protocol': 1, 'operation': 'superuser.create', 'values': {'email': 'test@example.com', 'password': 'Generated-example12!X'}})
        result = subprocess.run(['lua', '-e', script], input=body, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(events[-1]['type'], 'result')
        self.assertTrue(events[-1]['success'])
        self.assertNotIn('Generated-example12!X', result.stdout)

    @unittest.skipUnless(shutil.which('lua'), 'Lua interpreter unavailable')
    def test_outdated_base_reports_compatibility_error_not_field_error(self):
        current = (LIB / 'angelcloud/rpc.lua').read_text()
        legacy = current.replace('password_random=true,', '')
        self.assertNotEqual(legacy, current)
        script = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
        script += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end; "
        script += "package.preload['angelcloud.rpc']=function() return assert(load(" + json.dumps(legacy) + "))() end; "
        script += 'arg={"invoke"}; dofile(' + json.dumps(str(SCRIPT)) + ')'
        result = subprocess.run(['lua', '-e', script], input='{}', text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        response = json.loads(result.stdout)
        self.assertEqual(response['code'], 'rpc_sdk_outdated')
        self.assertIn('rebuild', response['message'])

    @unittest.skipUnless(shutil.which('lua'), 'Lua interpreter unavailable')
    def test_build_probe_checks_password_random_support(self):
        manifest = json.loads((TREE / 'runtime.json').read_text())
        checks = manifest['runtime']['smoke_tests']
        self.assertTrue(any('password_random' in check and 'rpc.validate' in check for check in checks))
        source = (LIB / 'angelcloud/rpc.lua').read_text()
        for version, expected in ((source, 0), (source.replace('password_random=true,', ''), 1)):
            script = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path; '
            script += 'local rpc=assert(load(' + json.dumps(version) + '))(); assert(rpc.validate({password={type="password_random"}},{password="sdk-compatibility-probe"}))'
            result = subprocess.run(['lua', '-e', script], capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, expected == 0)


@unittest.skipUnless(shutil.which('pocketbase'), 'PocketBase CLI unavailable')
class PocketBaseNativeCLITest(unittest.TestCase):
    def test_create_and_duplicate_rejection_with_running_server(self):
        with tempfile.TemporaryDirectory(prefix='angel-pb-rpc-') as temporary:
            root = Path(temporary)
            common = [shutil.which('pocketbase'), '--dir=' + str(root / 'pb_data'),
                      '--hooksDir=' + str(root / 'no-hooks'),
                      '--migrationsDir=' + str(root / 'no-migrations'), '--automigrate=false']
            # A fresh server automatically opens the installer in the user's browser.
            # Seed a separate account first; the account under test is still created
            # while the server is running, and all data stays in this temporary tree.
            seed = subprocess.run(common + ['superuser', 'create', '--',
                                  'bootstrap@example.com', 'temporary-test-bootstrap-12!'],
                                  capture_output=True, text=True, timeout=15)
            self.assertEqual(seed.returncode, 0, 'Temporary bootstrap account creation failed')
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            server = subprocess.Popen(common + ['serve', '--http=127.0.0.1:' + str(port)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                url = 'http://127.0.0.1:' + str(port)
                for _ in range(100):
                    try:
                        with urllib.request.urlopen(url + '/api/health', timeout=0.2) as response:
                            if response.status == 200:
                                break
                    except (OSError, urllib.error.URLError):
                        pass
                    if server.poll() is not None:
                        self.fail('PocketBase server stopped before becoming ready')
                    time.sleep(0.05)
                else:
                    self.fail('PocketBase server did not become ready')
                password = "test-only '\" $() \\ newline\n"
                command = common + ['superuser', 'create', '--', 'owner@example.com', password]
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, 'Native create failed')
                duplicate = subprocess.run(command[:-1] + ['different_test_password'], capture_output=True, text=True, timeout=15)
                self.assertNotEqual(duplicate.returncode, 0, 'Existing account was unexpectedly replaced')
                body = json.dumps({'identity': 'owner@example.com', 'password': password}).encode()
                request = urllib.request.Request(url + '/api/collections/_superusers/auth-with-password',
                                                 data=body, headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertTrue(json.load(response).get('token'))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == '__main__':
    unittest.main()
