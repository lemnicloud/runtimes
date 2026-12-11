import tempfile
import unittest
from pathlib import Path

import rebuild_runtimes as rebuild
import runtime

CATALOG = Path(__file__).resolve().parent.parent / 'catalog'


class RebuildRuntimesTest(unittest.TestCase):
    def test_weekly_rebuilds_name_enabled_catalog_runtimes(self):
        names = rebuild.load_names(rebuild.WEEKLY)
        records = {record['name']: record for record, _ in runtime.load_catalog(CATALOG)}
        self.assertTrue(names)
        for name in names:
            self.assertIn(name, records)
            self.assertTrue(records[name]['enabled'], name)

    def test_queue_rebuilds_sets_the_hidden_flag(self):
        class FakeAPI:
            def __init__(self):
                self.calls = []

            def records(self, collection):
                return [
                    {'id': 'rt1', 'name': 'odoo-20', 'enabled': True, 'pools': ['pool1']},
                    {'id': 'rt2', 'name': 'node-24', 'enabled': False, 'pools': ['pool1']},
                    {'id': 'rt3', 'name': 'empty', 'enabled': True, 'pools': []},
                ]

            def request(self, method, path, data):
                self.calls.append((method, path, data))

        api = FakeAPI()
        rebuild.queue_rebuilds(api, ['odoo-20'], dry_run=True)
        self.assertEqual(api.calls, [])
        rebuild.queue_rebuilds(api, ['odoo-20'])
        self.assertEqual(api.calls, [
            ('PATCH', '/api/collections/runtimes/records/rt1', {'rebuild': True}),
        ])
        with self.assertRaises(runtime.ConfigError):
            rebuild.queue_rebuilds(api, ['missing'])
        with self.assertRaises(runtime.ConfigError):
            rebuild.queue_rebuilds(api, ['node-24'])
        with self.assertRaises(runtime.ConfigError):
            rebuild.queue_rebuilds(api, ['empty'])

    def test_load_names_rejects_duplicates_and_non_arrays(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'weekly.json'
            path.write_text('["odoo-20", "odoo-20"]', encoding='utf-8')
            with self.assertRaises(runtime.ConfigError):
                rebuild.load_names(path)
            path.write_text('{"weekly": ["odoo-20"]}', encoding='utf-8')
            with self.assertRaises(runtime.ConfigError):
                rebuild.load_names(path)
