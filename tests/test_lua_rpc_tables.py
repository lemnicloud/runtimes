"""Direct CLI table enforcement, without PostgreSQL or host privileges."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests.runtime_test_support import lua_sdk_path

ROOT = Path(__file__).resolve().parent.parent
LIB = lua_sdk_path('postgresql')
DESC = ROOT / 'catalog/postgresql/rootfs/usr/local/share/angelbase/postgresql/descriptor.json'

@unittest.skipUnless(shutil.which('lua'), 'Lua unavailable')
class LuaTableContractTest(unittest.TestCase):
    def run_rpc(self, method, body):
        code = 'package.path=' + json.dumps(str(LIB / '?.lua')) + '..";"..package.path;'
        code += "package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end;"
        code += 'local r=require("angelbase.rpc");arg={' + json.dumps(method) + '};r.main({descriptor=' + json.dumps(str(DESC))
        code += ",tables={users=function(q) return {protocol=1,rows={{id='123',revision='revision-one',values={username='fixed-target',superuser=false},actions={['password.change']={available=true},['user.delete']={available=false,reason='Protected'}}}}} end},invoke={['password.change']=function(v) assert(v.username=='fixed-target');return r.success('Changed.') end,['user.create']=function(v) return r.success('Created.') end}})"
        result = subprocess.run(['lua', '-e', code], input=body if isinstance(body, str) else json.dumps(body), capture_output=True, text=True, timeout=5)
        return json.loads(result.stdout.splitlines()[-1])

    def test_read_and_table_context_enforcement(self):
        rows = self.run_rpc('read', {'protocol': 1, 'table': 'users', 'query': {'limit': 50}})
        self.assertEqual(rows['rows'][0]['values']['username'], 'fixed-target')
        self.assertNotIn('password', rows['rows'][0]['values'])
        context = {'table': 'users', 'action': 'password.change', 'row_key': '123', 'row_revision': 'revision-one'}
        request = {'protocol': 1, 'operation': 'password.change', 'context': context, 'values': {'password': 'test-only-password'}}
        self.assertTrue(self.run_rpc('invoke', request)['success'])
        request['values']['username'] = 'postgres'
        self.assertEqual(self.run_rpc('invoke', request)['code'], 'invalid_context')
        del request['values']['username'];context['row_revision'] = 'old'
        self.assertEqual(self.run_rpc('invoke', request)['code'], 'stale_row')
        del request['context']
        self.assertEqual(self.run_rpc('invoke', request)['code'], 'invalid_context')
        self.assertEqual(self.run_rpc('read', {'protocol': 1, 'operation': 'password.change'})['type'], 'error')

    def test_ambiguous_and_duplicate_json_are_rejected(self):
        for body in [
            '{"protocol":1,"protocol":1,"table":"users"}',
            '{"protocol":1,"table":"users","query":{"limit":1,"l\\u0069mit":50}}',
            '{"protocol":1,"table":"users","operation":"admin.password"}',
            '{"protocol":1,"table":"users","query":{"limit":101}}',
        ]:
            self.assertEqual(self.run_rpc('read', body)['type'], 'error', body)
