import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runtime
import update_versions as updater


class RuntimeUpdatesTest(unittest.TestCase):
    def test_github_pin_uses_archive_digest_and_numeric_version(self):
        for name, version in [('bun', '1.4.5'), ('pocketbase', '0.41.1'),
                              ('pocketid', '2.19.3'), ('vaultwarden', '1.37.5')]:
            repo, prefix, pattern = updater.RELEASES[name]
            digest = 'a' * 64
            archive = pattern.format(version=version)
            release = {'tag_name': prefix + version, 'assets': [
                {'name': archive + '.sha256', 'state': 'uploaded', 'digest': 'sha256:' + 'b' * 64},
                {'name': archive, 'state': 'uploaded', 'digest': 'sha256:' + digest},
            ]}
            with patch.object(updater, 'fetch_json', return_value=release):
                self.assertEqual(updater.github_pin(repo, prefix, pattern), (version, digest))
                release['assets'].pop()
                self.assertIsNone(updater.github_pin(repo, prefix, pattern))

    def test_go_pin_strips_download_prefix(self):
        digest = 'a' * 64
        release = {'stable': True, 'version': 'go1.27.4', 'files': [
            {'os': 'freebsd', 'arch': 'amd64', 'kind': 'archive', 'sha256': digest},
        ]}
        with patch.object(updater, 'fetch_json', return_value=[release]):
            self.assertEqual(updater.go_pin(), ('1.27.4', digest))

    def test_odoo_pin_updates_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Path(directory) / 'catalog'
            shutil.copytree(updater.CATALOG, catalog)
            pin = catalog / updater.ODOO_PIN
            pin.write_text('b' * 40 + '\n', encoding='utf-8')
            with patch.object(updater, 'odoo_commit', return_value='c' * 40):
                self.assertTrue(updater.update_odoo(catalog))
                self.assertEqual(pin.read_text(encoding='utf-8'), 'c' * 40 + '\n')
                self.assertFalse(updater.update_odoo(catalog))

    def test_odoo_commit_rejects_a_non_sha(self):
        with patch.object(updater, 'fetch_json', return_value={'sha': 'main'}):
            with self.assertRaises(runtime.ConfigError):
                updater.odoo_commit()

    def test_catalog_versions_are_numeric(self):
        for record, _ in runtime.load_catalog(updater.CATALOG):
            if version := record.get('version'):
                self.assertRegex(version, rf'^{updater.DOTTED_VERSION}$', record['name'])

    def test_versioned_companion_tracks_primary(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Path(directory) / 'catalog'
            shutil.copytree(updater.CATALOG, catalog)
            manifests = {p.parent.name: runtime.read_json(p) for p in catalog.glob('*/runtime.json')}
            versions = {name: '99.8.7_1,2' for name, _, _ in updater.package_requests(manifests)}
            go = manifests['go']['runtime']['version']
            with (patch.object(updater, 'github_pin', return_value=None),
                  patch.object(updater, 'go_pin', return_value=(go, 'a' * 64)),
                  patch.object(updater, 'wordpress_pin', return_value=None)):
                updater.update(catalog, versions)
            postgres = runtime.read_json(catalog / 'postgresql/runtime.json')['runtime']
            self.assertEqual(postgres['packages'],
                             ['postgresql18-server-99.8.7_1,2', 'postgresql18-contrib-99.8.7_1,2'])
            self.assertEqual(postgres['version'], '99.8.7')

    def test_package_pins_keep_base_and_companions_floating(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Path(directory) / 'catalog'
            shutil.copytree(updater.CATALOG, catalog)
            manifests = {p.parent.name: runtime.read_json(p) for p in catalog.glob('*/runtime.json')}
            versions = {name: '99.8.7_1,2' for name, _, _ in updater.package_requests(manifests)}
            base = manifests['node-24']['runtime']['parent']
            base_path = catalog / base / 'runtime.json'
            original_base = base_path.read_bytes()
            self.assertNotIn(base, versions)
            go = manifests['go']['runtime']['version']
            with (patch.object(updater, 'github_pin', return_value=None),
                  patch.object(updater, 'go_pin', return_value=(go, 'a' * 64)),
                  patch.object(updater, 'wordpress_pin', return_value=None)):
                updater.update(catalog, versions)
                records = {r['name']: r for r, _ in runtime.load_catalog(catalog)}
                node = records['node-24']
                self.assertEqual(node['packages'], ['node24-99.8.7_1,2', 'npm-node24', 'yarn-node24'])
                self.assertEqual(node['version'], '99.8.7')
                self.assertEqual(node['parent'], base)
                self.assertEqual(records['none']['parent'], base)
                self.assertEqual(base_path.read_bytes(), original_base)
                self.assertEqual(records['wordpress']['packages'], manifests['wordpress']['runtime']['packages'])
                manifests = {p.parent.name: runtime.read_json(p) for p in catalog.glob('*/runtime.json')}
                self.assertIn(('node-24', 'node24', '99.8.7_1,2'), updater.package_requests(manifests))
                versions['node-24'] = '99.8.7_2,2'
                updater.update(catalog, versions)
                node = runtime.read_json(catalog / 'node-24/runtime.json')['runtime']
                self.assertEqual(node['version'], '99.8.7')
                self.assertEqual(node['packages'][0], 'node24-99.8.7_2,2')
                after = {p: p.read_bytes() for p in catalog.glob('*/runtime.json')}
                updater.update(catalog, versions)
                self.assertEqual(after, {p: p.read_bytes() for p in catalog.glob('*/runtime.json')})
