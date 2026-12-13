import argparse
import copy
import io
import json
import urllib.error
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import runtime


def record(name='base', **extra):
    row = {field: '' for field in runtime.FIELDS}
    row.update(id='runtimeid', name=name, base=True, ondemand=False, enabled=True, pools=['poolid'],
               parent='', files=[], setup_commands=[], envs={}, smoke_tests=[],
               base_packages=['FreeBSD-set-minimal-jail'], packages=[], icon='',
               default_additional_ports=None,
               example_source_code='print("hello")\r\n', example_build_script='echo ok\n')
    row.update(extra)
    return row


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exception):
        return False


class FakeAPI:
    def __init__(self, rows):
        self.rows, self.writes = copy.deepcopy(rows), []

    def schema(self):
        return {'fields': [{'name': f} for f in runtime.MANAGED | runtime.SYSTEM]}

    def records(self, collection):
        return [{'id': 'poolid', 'name': 'pool'}] if collection == 'runner_pools' else self.rows

    def icon(self, row):
        return b'<svg/>' if row['icon'] else None

    def request(self, method, path, payload, icon=None):
        self.writes.append((method, path, payload, icon))
        return dict(payload, id='newid')


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def export(self, row, icon=None):
        runtime.write_record(self.root, row, {'runtimeid': 'base'}, {'poolid': 'pool'}, icon)
        return self.root / row['name']

    def test_legacy_manifest_defaults_to_ondemand_disabled(self):
        row = record()
        legacy = row.copy()
        del legacy['ondemand']
        configs = runtime.load_catalog(self.export(legacy))
        changes, _, _ = runtime.plan(FakeAPI([row]), configs)
        self.assertEqual(changes, [])

    def test_base_cannot_enable_ondemand(self):
        tree = self.export(record(ondemand=True))
        with self.assertRaisesRegex(runtime.ConfigError, 'base runtimes cannot enable ondemand'):
            runtime.load_record(tree)

    def test_default_additional_ports_roundtrip(self):
        row = record(default_port=8069, default_additional_ports=[
            {'port': 8072, 'label': 'websocket', 'routes': [
                {'path': 'websocket'},
                {'path': '/ws', 'exact': True, 'strip_path': True},
            ]},
        ])
        loaded, _ = runtime.load_record(self.export(row))
        self.assertEqual(loaded['default_additional_ports'], row['default_additional_ports'])

    def test_default_additional_ports_are_validated(self):
        cases = (
            [{'port': 8069}],
            [{'port': 8072}, {'port': 8072}],
            [{'port': 8072, 'routes': [{'path': '/.well-known/angelbase'}]}],
            [{'port': 0}],
            [{'port': 8072, 'slot': 1}],
            [{'port': 8072, 'routes': [{'path': '/api', 'exact': 'yes'}]}],
        )
        for ports in cases:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                runtime.write_record(root, record(name='base', default_port=8069, default_additional_ports=ports),
                                     {'runtimeid': 'base'}, {'poolid': 'pool'}, None)
                with self.assertRaises(runtime.ConfigError, msg=repr(ports)):
                    runtime.load_record(root / 'base')

    def test_exact_roundtrip(self):
        row = record(files=[{'path': '/z', 'contents': 'z\r\n', 'mode': '0600', 'owner': 1000},
                            {'path': '/a', 'contents': 'a\n', 'mode': '0755', 'owner': 'svc:svc'}],
                     setup_commands=['echo one\n', 'echo two'], envs={'MULTILINE': 'a\nb='},
                     required_envs={'PASS': {'secret': True, 'immutable': True}})
        loaded, icon = runtime.load_record(self.export(row))
        expected = {k: row[k] for k in runtime.MANAGED - {'icon'}}
        expected['pools'] = ['pool']
        self.assertEqual(loaded, expected)
        self.assertIsNone(icon)

    def test_resolved_setup_pin_roundtrip(self):
        version = 'v0.41.1'
        digest = 'a' * 64
        script = 'printf "%s\\n" "$VERSION"\r\n'
        command = (f"# angelbase runtime pin\nexport VERSION='{version}'\n"
                   f"export VERSION_SHA256='{digest}'\n" + script)
        tree = self.export(record(version=version, setup_commands=[command, command]))
        self.assertEqual((tree / 'setup/000.sh').read_bytes(), script.encode())
        manifest = runtime.read_json(tree / 'runtime.json')
        self.assertEqual(manifest['sha256'], digest)
        self.assertEqual(runtime.load_record(tree)[0]['setup_commands'], [command, command])
        self.assertEqual(runtime.plan(FakeAPI([record(version=version, setup_commands=[command, command])]), runtime.load_catalog(tree))[0], [])

    def test_export_preserves_manually_provided_setup(self):
        script = 'true\n'
        tree = self.export(record(version='1.2.3', setup_commands=[script]))
        self.assertEqual(runtime.load_record(tree)[0]['setup_commands'], [script])

    def test_sync_recovers_base_ready_before_repointing_child(self):
        base = record('base', definition_hash='base-hash')
        child = record('child', id='childid', version='1.2.3', base=False,
                       parent='runtimeid', base_packages=None, definition_hash='old-child-hash')
        api = FakeAPI([base, child])
        desired_child = child | {'version': '1.2.4'}
        runtime.write_record(self.root, desired_child, {'runtimeid': 'base'}, {'poolid': 'pool'}, None)
        self.export(base)
        configs = runtime.load_catalog(self.root)
        changes, existing, pools = runtime.plan(api, configs)
        original_records = api.records
        events = []

        def records(collection, sort='name'):
            if collection != 'runtime_versions':
                return original_records(collection)
            events.append('read')
            result = [{'runtime': 'runtimeid', 'pool': 'poolid', 'definition_hash': 'base-hash', 'version': 1, 'status': 'ready'}]
            if api.writes:
                result.append({'runtime': 'childid', 'pool': 'poolid', 'definition_hash': 'new-child-hash', 'version': 2, 'status': 'ready'})
            return result

        def request(method, path, payload, icon=None):
            events.append('write')
            api.writes.append((method, path, payload, icon))
            return child | payload | {'definition_hash': 'new-child-hash'}

        api.records, api.request = records, request
        runtime.sync(api, configs, changes, existing, pools)
        self.assertEqual(events, ['read', 'read', 'write', 'read'])
        self.assertEqual(api.writes[0][2], {'version': '1.2.4'})

    def test_sync_reports_failed_build_even_without_catalog_changes(self):
        child = record('node24', version='24.0.0', base=False, definition_hash='node-hash')
        api = FakeAPI([child])
        configs = runtime.load_catalog(self.export(child))
        changes, existing, pools = runtime.plan(api, configs)
        self.assertEqual(changes, [])
        with patch.object(api, 'records', return_value=[{
            'runtime': child['id'], 'pool': 'poolid', 'definition_hash': 'node-hash',
            'version': 1, 'status': 'failed',
        }]):
            with self.assertRaisesRegex(runtime.ConfigError, 'template v1 failed'):
                runtime.sync(api, configs, changes, existing, pools)
        self.assertEqual(api.writes, [])

    def test_single_runtime_selection_excludes_siblings(self):
        selected = self.export(record())
        self.export(record('other', id='otherid'))
        configs = runtime.load_catalog(selected)
        self.assertEqual([row['name'] for row, _ in configs], ['base'])
        self.assertEqual(configs, [runtime.load_record(selected)])
        self.assertEqual(len(runtime.load_catalog(self.root)), 2)

    def test_single_runtime_symlink_rejected(self):
        selected = self.export(record())
        link = self.root / 'alias'
        link.symlink_to(selected, target_is_directory=True)
        with self.assertRaises(runtime.ConfigError):
            runtime.load_catalog(link)

    def test_null_arrays(self):
        loaded, _ = runtime.load_record(self.export(record(files=None, setup_commands=None)))
        self.assertIsNone(loaded['files'])
        self.assertIsNone(loaded['setup_commands'])

    def test_icon(self):
        _, icon = runtime.load_record(self.export(record(icon='node_random.svg'), b'<svg/>'))
        self.assertEqual(icon, ('icon.svg', b'<svg/>'))

    def test_export_plan_noop(self):
        row = record(icon='base_x.svg')
        self.export(row, b'<svg/>')
        api = FakeAPI([row])
        self.assertEqual(runtime.plan(api, runtime.load_catalog(self.root))[0], [])
        self.assertEqual(api.writes, [])

    def test_apply_only_changed_fields(self):
        row = record()
        tree = self.export(row)
        (tree / 'examples/source.txt').write_text('new code')
        api = FakeAPI([row])
        changes, existing, pools = runtime.plan(api, runtime.load_catalog(tree))
        self.assertEqual(changes[0][3], ['example_source_code'])
        runtime.apply(api, changes, existing, pools)
        self.assertEqual(api.writes[0][0], 'PATCH')
        self.assertEqual(api.writes[0][2], {'example_source_code': 'new code'})

    def test_source_traversal_and_symlink(self):
        for source in ('../outside', '/etc/passwd', 'a/../../b', 'a//b', 'a\\b'):
            with self.assertRaises(runtime.ConfigError):
                runtime.local_path(self.root, source)
        (self.root / 'link').symlink_to('/tmp', target_is_directory=True)
        with self.assertRaises(runtime.ConfigError):
            runtime.local_path(self.root, 'link/file')

    def test_duplicate_file(self):
        row = record(files=[{'path': '/x', 'contents': 'a'}, {'path': '/x', 'contents': 'b'}])
        with self.assertRaises(runtime.ConfigError):
            self.export(row)

    def test_duplicate_json_and_unknown_field(self):
        path = self.export(record()) / 'runtime.json'
        text = path.read_text()
        path.write_text(text.replace('"format": 1', '"format": 1, "format": 1'))
        with self.assertRaises(runtime.ConfigError):
            runtime.load_record(path.parent)
        path.write_text(text.replace('"name": "base"', '"name": "base", "definition_hash": "unsafe"'))
        with self.assertRaises(runtime.ConfigError):
            runtime.load_record(path.parent)

    def test_unknown_pool_before_writes(self):
        self.export(record())
        configs = runtime.load_catalog(self.root)
        configs[0][0]['pools'] = ['unknown']
        api = FakeAPI([])
        with self.assertRaises(runtime.ConfigError):
            runtime.plan(api, configs)
        self.assertFalse(api.writes)

    def test_schema_drift(self):
        api = object.__new__(runtime.API)
        fields = [{'name': f} for f in runtime.MANAGED | runtime.SYSTEM | {'future_field'}]
        with patch.object(api, 'request', return_value={'fields': fields}):
            with self.assertRaises(runtime.ConfigError):
                api.schema()

    def test_new_base_before_child(self):
        self.export(record())
        self.export(record('child', base=False, parent='runtimeid'))
        api = FakeAPI([])
        changes, existing, pools = runtime.plan(api, list(reversed(runtime.load_catalog(self.root))))
        runtime.apply(api, changes, existing, pools)
        self.assertEqual([write[2]['name'] for write in api.writes], ['base', 'child'])
        self.assertEqual(api.writes[1][2]['parent'], 'newid')

    def test_http_validation_error_exposes_fields_without_values(self):
        api = object.__new__(runtime.API)
        api.url, api.token = 'https://example.com', 'token_canary'
        body = json.dumps({'message': 'request password=secret_canary', 'data': {
            'smoke_tests': {'code': 'validation_invalid', 'message': 'secret_canary'},
            'files': {'code': 'secret_canary', 'message': 'contents_canary'},
            'unknown_secret_field': {'code': 'validation_invalid'},
        }}).encode()
        error = urllib.error.HTTPError(api.url, 400, 'Bad Request', {}, io.BytesIO(body))
        with patch('runtime._api_opener.open', side_effect=error):
            with self.assertRaises(runtime.ConfigError) as caught:
                api.request('POST', '/api/collections/runtimes/records', {'password': 'secret_canary'})
        message = str(caught.exception)
        self.assertIn('HTTP 400', message)
        self.assertIn('smoke_tests [validation_invalid]', message)
        self.assertIn('files', message)
        for private in ('secret_canary', 'contents_canary', 'token_canary', 'unknown_secret_field'):
            self.assertNotIn(private, message)

    def test_backend_origin_and_redirect_policy(self):
        for url in ('https://example.com/path', 'https://example.com?query', 'https://user@example.com'):
            with self.assertRaises(runtime.ConfigError):
                runtime.API(url)
        handler = runtime._NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 307, '', {}, 'https://example.com'))

    def test_non_json_http_error_remains_safe(self):
        error = urllib.error.HTTPError('https://example.com', 403, 'Forbidden', {}, io.BytesIO(b'<html>secret_canary</html>'))
        self.assertEqual(runtime.validation_details(error), '')

    def test_get_retries_a_transient_gateway_error(self):
        api = object.__new__(runtime.API)
        api.url, api.token = 'https://example.com', 'token'
        error = urllib.error.HTTPError(api.url, 502, 'Bad Gateway', {}, io.BytesIO(b'<html>bad gateway</html>'))
        ok = Response(b'{"items": [], "totalPages": 1}')
        with patch('runtime._api_opener.open', side_effect=[error, ok]) as urlopen, \
                patch('runtime.time.sleep') as sleep:
            self.assertEqual(api.records('runtime_versions', sort='-version,id'), [])
        self.assertEqual(urlopen.call_count, 2)
        self.assertIn("fields=runtime,pool,version,status,definition_hash", urlopen.call_args.args[0].full_url)
        sleep.assert_called_once_with(runtime.RETRY_DELAYS[0])

    def test_get_gives_up_after_transient_gateway_errors(self):
        api = object.__new__(runtime.API)
        api.url, api.token = 'https://example.com', 'token'
        error = urllib.error.HTTPError(api.url, 503, 'Service Unavailable', {}, io.BytesIO(b''))
        with patch('runtime._api_opener.open', side_effect=error) as urlopen, \
                patch('runtime.time.sleep') as sleep:
            with self.assertRaises(runtime.ConfigError) as caught:
                api.request('GET', '/api/collections/runtimes/records')
        self.assertEqual(urlopen.call_count, 1 + len(runtime.RETRY_DELAYS))
        self.assertEqual(sleep.call_count, len(runtime.RETRY_DELAYS))
        self.assertIn('HTTP 503', str(caught.exception))
        self.assertNotIn('authentication', str(caught.exception))

    def test_writes_do_not_retry_a_transient_gateway_error(self):
        api = object.__new__(runtime.API)
        api.url, api.token = 'https://example.com', 'token'
        error = urllib.error.HTTPError(api.url, 502, 'Bad Gateway', {}, io.BytesIO(b''))
        with patch('runtime._api_opener.open', side_effect=error) as urlopen, \
                patch('runtime.time.sleep') as sleep:
            with self.assertRaises(runtime.ConfigError):
                api.request('PATCH', '/api/collections/runtimes/records/runtimeid', {'name': 'base'})
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_rebase_updates_all_children_and_preserves_bases_and_assets(self):
        old = self.export(record())
        target = self.export(record('next-base', id='newbaseid'))
        first = self.export(record('first', base=False, parent='runtimeid', freebsd_release=''))
        disabled = self.export(record('disabled', base=False, enabled=False, parent='', freebsd_release=''))
        current = self.export(record('current', base=False, parent='runtimeid', freebsd_release=''))
        path = current / 'runtime.json'
        manifest = runtime.read_json(path); manifest['runtime']['parent'] = 'next-base'
        path.write_text(runtime.dump(manifest))
        untouched = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and p not in [first/'runtime.json', disabled/'runtime.json']}
        before = runtime.read_json(first/'runtime.json')
        with patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(runtime.rebase(self.root, 'next-base'), 2)
            self.assertEqual(runtime.rebase(self.root, 'next-base'), 0)
        for tree in [first, disabled, current]:
            self.assertEqual(runtime.read_json(tree/'runtime.json')['runtime']['parent'], 'next-base')
        after = runtime.read_json(first/'runtime.json')
        before['runtime']['parent'] = 'next-base'
        self.assertEqual(after, before)
        for p, contents in untouched.items():
            self.assertEqual(p.read_bytes(), contents, str(p))

    def test_rebase_preflights_entire_batch_and_target(self):
        self.export(record())
        self.export(record('child', base=False, parent='runtimeid', freebsd_release=''))
        bad = self.export(record('last-child', base=False, parent='runtimeid', freebsd_release=''))
        path = bad/'runtime.json'; manifest = runtime.read_json(path)
        manifest['runtime']['pools'] = ['elsewhere']; path.write_text(runtime.dump(manifest))
        original = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        for target in ['missing', 'child', 'base']:
            with self.assertRaises(runtime.ConfigError):
                runtime.rebase(self.root, target)
            for p, contents in original.items():
                self.assertEqual(p.read_bytes(), contents)
        path = bad/'runtime.json'; manifest = runtime.read_json(path)
        manifest['runtime']['pools'] = ['pool']; path.write_text(runtime.dump(manifest))
        base = self.root/'base/runtime.json'; manifest = runtime.read_json(base)
        manifest['runtime']['enabled'] = False; base.write_text(runtime.dump(manifest))
        with self.assertRaises(runtime.ConfigError):
            runtime.rebase(self.root, 'base')

    def test_rebase_cli_dry_run_never_authenticates_or_writes(self):
        self.export(record())
        child = self.export(record('child', base=False, parent='', freebsd_release=''))
        path = child/'runtime.json'; original = path.read_bytes()
        output = io.StringIO()
        with patch('sys.argv', ['runtime.py', 'rebase', str(self.root), 'base', '--dry-run']), patch('runtime.API', side_effect=AssertionError('must stay offline')), patch('sys.stdout', new=output):
            self.assertEqual(runtime.main(), 0)
        self.assertEqual(path.read_bytes(), original)
        self.assertIn('1 runtime(s) would be updated', output.getvalue())
        with patch('sys.argv', ['runtime.py', 'rebase', str(self.root), 'base']), patch('runtime.API', side_effect=AssertionError('must stay offline')), patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(runtime.main(), 0)
        self.assertEqual(runtime.read_json(path)['runtime']['parent'], 'base')

    def test_auth_environment_defaults_password_file_and_prompt(self):
        work = self.root/'work'; work.mkdir()
        (self.root/'passwd').write_text('stray-canary\n')
        explicit = work/'explicit'; explicit.write_text('explicit-canary\n')
        environment = {'ANGELBASE_TOKEN': '', 'ANGELBASE_URL': 'https://env.example.com', 'ANGELBASE_EMAIL': 'env@example.com', 'ANGELBASE_PASSWORD_FILE': str(explicit)}
        with patch.dict('runtime.os.environ', environment):
            parser = argparse.ArgumentParser(); runtime.add_credential_arguments(parser)
            args = parser.parse_args([])
        self.assertEqual((args.url, args.email, args.password_file), ('https://env.example.com', 'env@example.com', str(explicit)))
        with patch.dict('runtime.os.environ', {}, clear=True):
            parser = argparse.ArgumentParser(); runtime.add_credential_arguments(parser)
            args = parser.parse_args([])
        self.assertEqual((args.url, args.email, args.password_file), (runtime.DEFAULT_URL, None, None))
        with patch.dict('runtime.os.environ', {'ANGELBASE_TOKEN': ''}), patch('runtime.Path', side_effect=lambda value: work/value), patch.object(runtime.API, 'request', return_value={'token':'auth-token'}) as request, patch('runtime.getpass.getpass', return_value='prompt-canary') as prompt:
            with self.assertRaises(runtime.ConfigError):
                runtime.API('https://example.com')
            request.assert_not_called()
            runtime.API('https://example.com', 'user@example.com')
            self.assertEqual(request.call_args.args[2]['password'], 'prompt-canary')
            prompt.assert_called_once()
            runtime.API('https://example.com', 'user@example.com', 'explicit')
            self.assertEqual(request.call_args.args[2]['password'], 'explicit-canary')
            with self.assertRaises(FileNotFoundError):
                runtime.API('https://example.com', 'user@example.com', 'missing')
            self.assertEqual(prompt.call_count, 1)
        with patch.dict('runtime.os.environ', {'ANGELBASE_TOKEN':'existing-token'}), patch('runtime.Path', side_effect=AssertionError('token auth must not read password files')), patch.object(runtime.API, 'request') as request:
            self.assertEqual(runtime.API('https://example.com').token, 'existing-token')
            request.assert_not_called()

    def test_pull_refuses_overwrite(self):
        with self.assertRaises(runtime.ConfigError):
            runtime.pull(FakeAPI([]), self.root)


if __name__ == '__main__':
    unittest.main()
