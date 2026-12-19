import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import templates
from runtime import ConfigError

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'catalog'


class FakeAPI:
    def __init__(self, rows=()):
        self.rows, self.writes = list(rows), []

    def records(self, collection):
        assert collection == 'service_templates'
        return self.rows

    def request(self, method, path, payload):
        self.writes.append((method, path, payload))
        return payload


class ServiceTemplatesTest(unittest.TestCase):
    def setUp(self):
        self.templates = templates.load_templates(ROOT / 'templates')
        self.wordpress = copy.deepcopy(self.templates['wordpress'])

    def refused(self, message):
        with self.assertRaisesRegex(ConfigError, message):
            templates.check_template(self.wordpress, CATALOG)

    def test_repository_templates_match_the_catalog(self):
        self.assertLessEqual({'odoo', 'wordpress'}, set(templates.validate(ROOT / 'templates', CATALOG)))

    def test_descriptor_is_found_through_the_manifest(self):
        # Odoo installs its descriptor under angelbase/odoo, not angelbase/odoo-20.
        self.assertIn('manager.password', templates.load_descriptor(CATALOG, 'odoo-20')['operations'])
        self.assertIsNone(templates.load_descriptor(CATALOG, 'bun'))

    def test_changed_runtimes_are_noticed(self):
        steps = {step['run']: step for step in self.wordpress['steps'] if 'run' in step}
        create = steps['user.create']
        for target, key, value, message in (
            (create, 'run', 'user.add', 'not an operation'),
            (create, 'run', 'admin.password', 'does not take'),
            (create, 'table', 'accounts', 'not an action of table'),
            (create['values'], 'role', 'x', 'does not take role'),
            (create['if_exists'], 'run', 'user.create', 'not a row action'),
            (create['if_exists'], 'match', {'login': 'x'}, 'no column login'),
            (create['if_exists'], 'values', {'username': 'x', 'password': 'y'}, 'does not take username'),
            (steps['site.install'], 'values', {}, 'needs '),
            (self.wordpress['services']['db'], 'runtime', 'mysql', 'unknown runtime'),
            (self.wordpress['services']['db'], 'runtime', 'bun', 'no operations'),
        ):
            with self.subTest(message=message, key=key):
                missing = key not in target
                before = target.get(key)
                target[key] = value
                self.refused(message)
                if missing:
                    del target[key]
                else:
                    target[key] = before
        templates.check_template(self.wordpress, CATALOG)

    def test_directory_name_and_manifest_are_required(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            with self.assertRaisesRegex(ConfigError, 'no service templates'):
                templates.load_templates(root)
            (root / 'blog').mkdir()
            with self.assertRaisesRegex(ConfigError, 'template.json'):
                templates.load_templates(root)
            (root / 'blog/template.json').write_text(json.dumps(self.wordpress))
            with self.assertRaisesRegex(ConfigError, 'match the directory'):
                templates.load_templates(root)
            (root / 'blog/template.json').write_text('{"name": "blog"}')
            with self.assertRaisesRegex(ConfigError, 'blog: incomplete'):
                templates.validate(root, CATALOG)

    def test_apply_writes_only_definitions(self):
        row = {'id': 'abc', 'name': 'wordpress', 'definition': self.wordpress, 'enabled': True, 'sort_order': 3}
        others = [{'id': name, 'name': name, 'definition': definition} for name, definition in self.templates.items() if name != 'wordpress']
        self.assertEqual(templates.plan(FakeAPI([row, *others]), self.templates), ([], []))

        old = dict(row, definition=dict(self.wordpress, title='Old'))
        api = FakeAPI([old, *others, dict(row, id='def', name='retired')])
        changes, unknown = templates.plan(api, self.templates)
        self.assertEqual(unknown, ['retired'])
        with patch('sys.stdout', new=io.StringIO()):
            templates.apply(api, changes)
            self.assertEqual(api.writes, [('PATCH', templates.COLLECTION + '/abc', {'definition': self.templates['wordpress']})])
            api = FakeAPI()
            templates.apply(api, templates.plan(api, self.templates)[0])
        self.assertEqual(api.writes, [('POST', templates.COLLECTION, {'name': name, 'definition': definition}) for name, definition in self.templates.items()])

    def test_apply_needs_write(self):
        api = FakeAPI()
        with patch('sys.argv', ['templates.py', 'apply']), patch('templates.API', return_value=api), \
                patch('sys.stdout', new=io.StringIO()), patch('sys.stderr', new=io.StringIO()) as errors:
            self.assertEqual(templates.main(), 1)
        self.assertIn('--write', errors.getvalue())
        self.assertEqual(api.writes, [])


if __name__ == '__main__':
    unittest.main()
