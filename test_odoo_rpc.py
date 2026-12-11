"""Odoo RPC checks: manager hash, request timeout floor and worker sizing."""
import importlib.util
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


MB = 1024 * 1024
STATE = {
    'format': 1, 'database': 'db.example.com:5432', 'database_user': 'odoo',
    'database_password': 'db-password', 'manager_password_hash': 'hash',
}


def conf_values(text):
    values = {}
    for line in text.splitlines():
        if ' = ' in line and not line.startswith('#'):
            key, value = line.split(' = ', 1)
            values[key] = value
    return values


class OdooRuntimeConfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rpc = load_rpc()
        root = Path(self.tmp.name)
        self.rpc.ROOT = root
        self.rpc.STATE = root / '.angelbase-odoo.json'
        self.rpc.CONF = root / 'odoo.conf'
        self.rpc.LOCK = root / '.angelbase-odoo.lock'

    def tearDown(self):
        self.tmp.cleanup()

    def write_state(self, **extra):
        self.rpc.STATE.write_text(json.dumps(dict(STATE, **extra)) + '\n')
        self.rpc.STATE.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def conf(self, env, state=None):
        base = {'PORT': '8069'}
        with mock.patch.dict(os.environ, dict(base, **env), clear=True), \
                mock.patch.object(os, 'cpu_count', return_value=64):
            return conf_values(self.rpc._conf_text(dict(STATE, **(state or {})), 'hash'))

    def sizing(self, cpu, memory, websocket=True):
        env = {}
        if cpu is not None:
            env['ANGEL_CPU'] = cpu
        if memory is not None:
            env['ANGEL_MEMORY'] = memory
        if websocket:
            env['ADDITIONAL_PORT_1'] = '8072'
        conf = self.conf(env)
        return (
            int(conf['workers']),
            int(conf['limit_memory_soft']) // MB,
            int(conf['limit_memory_hard']) // MB,
            int(conf['db_maxconn']),
        )

    def test_workers_follow_cpu_and_memory(self):
        cases = [
            # cpu, memory MB -> workers, soft MB, hard MB, db_maxconn
            ('0.5', '1024', (1, 512, 640, 8)),
            ('1', '2048', (2, 512, 640, 8)),
            ('2', '4096', (4, 682, 852, 5)),
            ('4', '1024', (1, 512, 640, 8)),
            ('4', '8192', (8, 819, 1023, 3)),
            ('16', '65536', (14, 4096, 5120, 2)),
        ]
        for cpu, memory, expected in cases:
            with self.subTest(cpu=cpu, memory=memory):
                self.assertEqual(self.sizing(cpu, memory), expected)

    def test_processes_fit_the_cell(self):
        for cpu, memory in (('1', '2048'), ('2', '4096'), ('4', '8192'), ('8', '16384')):
            with self.subTest(cpu=cpu, memory=memory):
                workers, soft, _hard, db_maxconn = self.sizing(cpu, memory)
                processes = workers + 2
                self.assertLessEqual(workers * self.rpc.PROCESS_MEMORY_MB, int(memory))
                self.assertLessEqual(processes * soft, int(memory))
                self.assertLessEqual(processes * db_maxconn, self.rpc.DB_CONNECTION_BUDGET)

    def test_without_websocket_one_more_worker_fits(self):
        self.assertEqual(self.sizing('4', '2048', websocket=False)[0], 5)
        self.assertEqual(self.sizing('4', '2048')[0], 4)

    def test_missing_or_invalid_reservation_runs_one_worker(self):
        # Never the host's CPUs (patched to 64). Without memory, the limits
        # assume the runtime minimum; with it, one worker gets its share.
        cases = [
            (None, None, (512, 640)), ('4', None, (512, 640)), ('', '', (512, 640)),
            ('4', '0', (512, 640)), ('4', '4096.5', (512, 640)),
            ('4', '-4096', (512, 640)), ('4', 'lots', (512, 640)),
            (None, '4096', (1365, 1706)), ('abc', '4096', (1365, 1706)),
            ('0', '4096', (1365, 1706)), ('-1', '4096', (1365, 1706)),
            ('nan', '4096', (1365, 1706)), ('inf', '4096', (1365, 1706)),
        ]
        for cpu, memory, limits in cases:
            with self.subTest(cpu=cpu, memory=memory):
                workers, soft, hard, db_maxconn = self.sizing(cpu, memory)
                self.assertEqual(workers, 1)
                self.assertEqual((soft, hard), limits)
                self.assertEqual(db_maxconn, 8)

    def test_stored_timeout_below_floor_is_raised(self):
        for stored, expected in ((0, 30), (5, 30), (-1, 30), (30, 30), (120, 120),
                                 (86400, 86400), (86401, 120), ('bad', 120)):
            with self.subTest(stored=stored):
                conf = self.conf({}, {'limit_time_real': stored})
                self.assertEqual(conf['limit_time_real'], str(expected))

    def test_read_server_reports_raised_timeout(self):
        self.write_state(limit_time_real=0)
        self.assertEqual(self.rpc.read_server()['values']['limit_time_real'], 30)

    def test_configure_server_rejects_timeout_below_floor(self):
        self.write_state()
        for value in (0, 29, -5):
            with self.subTest(value=value):
                with self.assertRaises(self.rpc.Failure) as raised:
                    self.rpc.configure_server({'values': {'limit_time_real': value}})
                self.assertEqual(raised.exception.code, 'validation_failed')
                self.assertEqual(raised.exception.message,
                                 'The request timeout must be between 30 and 86400 seconds.')
        self.assertFalse(self.rpc.CONF.exists())

    def test_configure_server_accepts_floor(self):
        self.write_state(limit_time_real=0)
        with mock.patch.dict(os.environ, {'PORT': '8069'}, clear=True):
            self.assertTrue(self.rpc.configure_server({'values': {'limit_time_real': 30}})['ok'])
        self.assertEqual(json.loads(self.rpc.STATE.read_text())['limit_time_real'], 30)
        self.assertIn('limit_time_real = 30\n', self.rpc.CONF.read_text())

    def test_descriptor_minimum_matches_floor(self):
        descriptor = json.loads((ROOT / 'catalog/odoo-20/rootfs/usr/local/share/angelbase/odoo/descriptor.json').read_text())
        field = descriptor['operations']['server.configure']['fields']['limit_time_real']
        self.assertEqual(field['minimum'], self.rpc.MIN_LIMIT_TIME_REAL)
        self.assertEqual(field['maximum'], self.rpc.MAX_LIMIT_TIME_REAL)


if __name__ == '__main__':
    unittest.main()
