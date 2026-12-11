"""Odoo RPC checks: the conf manager hash wins over stale state."""
import importlib.util
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE = ROOT / 'catalog/odoo-20/rootfs/usr/local/libexec/angelbase-odoo-rpc.py'


def load_rpc():
    spec = importlib.util.spec_from_file_location('odoo_rpc', SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OdooManagerHashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rpc = load_rpc()
        root = Path(self.tmp.name)
        self.rpc.ROOT = root
        self.rpc.STATE = root / '.angelbase-odoo.json'
        self.rpc.CONF = root / 'odoo.conf'
        self.rpc.LOCK = root / '.angelbase-odoo.lock'
        self.rpc._connect = lambda *args: None

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        path.write_text(text)
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def test_configure_keeps_rotated_conf_hash(self):
        self.write(self.rpc.STATE, json.dumps({
            'format': 1, 'database': 'db.example.com:5432', 'database_user': 'odoo',
            'database_password': 'db-password', 'manager_password_hash': 'old-hash',
        }) + '\n')
        self.write(self.rpc.CONF, '[options]\nadmin_passwd = rotated-hash\n')
        self.assertTrue(self.rpc.read_manager()['fields']['manager_password']['is_set'])
        result = self.rpc.configure({'values': {
            'database': 'db.example.com:5432', 'database_user': 'odoo',
            'database_password': 'new-db-password',
        }})
        self.assertTrue(result['ok'])
        state = json.loads(self.rpc.STATE.read_text())
        self.assertEqual(state['manager_password_hash'], 'rotated-hash')
        self.assertEqual(state['database_password'], 'new-db-password')
        self.assertIn('admin_passwd = rotated-hash', self.rpc.CONF.read_text())

    def test_read_manager_without_any_hash(self):
        self.assertFalse(self.rpc.read_manager()['fields']['manager_password']['is_set'])


if __name__ == '__main__':
    unittest.main()
