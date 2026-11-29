import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runtime
import update_versions as updater


class RuntimeUpdatesTest(unittest.TestCase):
    def test_github_pin_uses_archive_digest_and_exact_tag(self):
        for tag, name in [('v0.41.1', 'pocketbase'), ('1.37.5', 'vaultwarden')]:
            repo, pattern = updater.RELEASES[name]
            digest = 'a' * 64
            archive = pattern.format(version=tag.removeprefix('v'))
            release = {'tag_name': tag, 'assets': [
                {'name': archive + '.sha256', 'state': 'uploaded', 'digest': 'sha256:' + 'b' * 64},
                {'name': archive, 'state': 'uploaded', 'digest': 'sha256:' + digest},
            ]}
            with patch.object(updater, 'fetch_json', return_value=release):
                self.assertEqual(updater.github_pin(repo, pattern), (tag, digest))
                release['assets'].pop()
                self.assertIsNone(updater.github_pin(repo, pattern))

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
                self.assertEqual(node['version'], '99.8.7_1,2')
                self.assertEqual(node['parent'], base)
                self.assertEqual(records['none']['parent'], base)
                self.assertEqual(base_path.read_bytes(), original_base)
                self.assertEqual(records['wordpress']['packages'], manifests['wordpress']['runtime']['packages'])
                after = {p: p.read_bytes() for p in catalog.glob('*/runtime.json')}
                updater.update(catalog, versions)
                self.assertEqual(after, {p: p.read_bytes() for p in catalog.glob('*/runtime.json')})
