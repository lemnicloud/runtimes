import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.runtime_test_support import lua_sdk_path

ROOT = Path(__file__).resolve().parent.parent
LIB = lua_sdk_path('pocketbase')
DESC = ROOT / "catalog/pocketbase/rootfs/usr/local/share/angelbase/pocketbase/descriptor.json"

@unittest.skipUnless(shutil.which("lua"), "Lua interpreter unavailable")
class LuaRPCTest(unittest.TestCase):
    def call(self, method, body="", uid=1000):
        script = "package.path=" + json.dumps(str(LIB / "?.lua")) + "..';'..package.path; "
        script += "package.preload['posix.unistd']=function() return {geteuid=function() return " + str(uid) + " end} end; "
        script += "arg={" + json.dumps(method) + "}; local rpc=require('angelbase.rpc'); rpc.main({descriptor=" + json.dumps(str(DESC)) + ",invoke={['superuser.create']=function(v) rpc.progress('Saving'); return rpc.success('Saved') end}})"
        return subprocess.run(["lua", "-e", script], input=body, text=True, capture_output=True)

    def test_describe_keyed_operations_and_post_install(self):
        result = self.call("describe")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["operations"]["superuser.create"]["post_install"])
        self.assertEqual(data["operations"]["superuser.create"]["fields"]["password"]["type"], "password_random")

    def test_inspect_requires_no_input(self):
        result = self.call("inspect")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "ready")

    def test_uid_zero_and_other_users_rejected(self):
        for uid in (0, 501, 1001):
            result = self.call("describe", uid=uid)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)["code"], "wrong_uid")

    def test_password_characters_remain_data(self):
        password = "secret '\" $() \\ whitespace\n"
        result = self.call("invoke", json.dumps({"protocol": 1, "operation": "superuser.create", "values": {"email": "owner@example.com", "password": password}}))
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([event["type"] for event in events], ["progress", "result"])
        self.assertNotIn(password, result.stdout)

    def test_invalid_values_and_trailing_document(self):
        for body in ({"protocol": 1, "operation": "superuser.create", "values": {"email": "owner@example.com", "password": "short"}}, {"protocol": 1, "operation": "unknown", "values": {}}):
            result = self.call("invoke", json.dumps(body))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)["type"], "error")
        result = self.call("invoke", '{} {}')
        self.assertNotEqual(result.returncode, 0)

if __name__ == "__main__": unittest.main()
