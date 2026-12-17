#!/usr/bin/env python3
"""Version complete PocketBase runtime definitions as editable local files.

pull exports to a NEW directory. plan is read-only. apply and sync require --write.
sync applies in dependency order and waits for runtime template builds.
rebase CATALOG BASE updates all local non-base parents; --dry-run previews it.
Credentials: ANGELBASE_TOKEN, or a superuser email (--email or ANGELBASE_EMAIL)
with --password-file, ANGELBASE_PASSWORD_FILE or a hidden password prompt.
The backend is --url, ANGELBASE_URL or https://angelbase.ai.id.
"""
import argparse
import getpass
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

FIELDS = set('''name base_packages packages envs smoke_tests pools audit_policy enabled
 display_name description sort_order example_entrypoint application entrypoint
 default_port private required_envs min_cpu min_memory_mb shell required_mount_path requirements
 example_source_filename example_source_code example_build_script example_entrypoint_editor
 env_reference base parent freebsd_release service_user example_build_script_prefill'''.split())
OPTIONAL = {'ondemand', 'client_ip_header', 'rpc', 'audit_policy', 'compiled_default', 'target_binary_example', 'target_binary_example_editor', 'version', 'skill', 'default_additional_ports'}
FIELDS |= OPTIONAL
MANAGED = FIELDS | {'files', 'setup_commands', 'icon'}
SYSTEM = {'id', 'created', 'updated', 'definition_hash', 'rebuild'}
TEXT = {'example_source_code': 'examples/source.txt', 'example_build_script': 'examples/build.sh', 'skill': 'SKILL.md'}
NAME = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$')
VERSION = r'[A-Za-z0-9][A-Za-z0-9._+,-]{0,127}'
SHA256 = r'[0-9a-f]{64}'
SETUP_PIN = re.compile(rf"\A# angelbase runtime pin\nexport VERSION='({VERSION})'\n(?:export VERSION_SHA256='({SHA256})'\n)?")
ROUTE_PATH = re.compile(r'^(/[A-Za-z0-9._~-]+)+$')
DEFAULT_URL = 'https://angelbase.ai.id'
RESERVED_ROUTE_PATHS = ('/.well-known/angelbase', '/.well-known/acme-challenge')
MAX_DEFAULT_PORTS = 9
MAX_DEFAULT_ROUTES = 20
# A proxy in front of PocketBase answers 502/503/504 while the backend restarts.
# Reads are safe to repeat, so sync can ride out a minute of gateway errors.
TRANSIENT_STATUS = frozenset({502, 503, 504})
RETRY_DELAYS = (5, 10, 20, 30, 30)


def normalize_route_path(raw, exact):
    if not isinstance(raw, str):
        raise ConfigError('a default route path must be a string')
    path = '/' + raw.strip().strip('/')
    if path == '/' or len(path) > 128 or not ROUTE_PATH.fullmatch(path):
        raise ConfigError(f'invalid default route path: {raw!r}')
    if any(part in ('.', '..') for part in path[1:].split('/')):
        raise ConfigError(f'invalid default route path: {raw!r}')
    lower = path.lower()
    for reserved in RESERVED_ROUTE_PATHS:
        if lower == reserved or lower.startswith(reserved + '/') or (not exact and reserved.startswith(lower + '/')):
            raise ConfigError(f'{reserved} is reserved for the platform')
    return path


def validate_default_ports(ports, primary):
    if not isinstance(ports, list) or len(ports) > MAX_DEFAULT_PORTS:
        raise ConfigError(f'default_additional_ports must be a list of at most {MAX_DEFAULT_PORTS} listeners')
    used = {primary} if isinstance(primary, int) and not isinstance(primary, bool) and primary > 0 else set()
    routes = 0
    seen = set()
    for index, spec in enumerate(ports, start=1):
        if not isinstance(spec, dict) or set(spec) - {'port', 'label', 'routes'} or 'port' not in spec:
            raise ConfigError(f'default_additional_ports slot {index}: use port, optional label and routes')
        port = spec['port']
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ConfigError(f'default_additional_ports slot {index}: the port must be between 1 and 65535')
        if port in used:
            raise ConfigError(f'default_additional_ports slot {index}: port {port} is already used')
        used.add(port)
        label = spec.get('label', '')
        if not isinstance(label, str) or len(label) > 64:
            raise ConfigError(f'default_additional_ports slot {index}: the label must be a string of at most 64 characters')
        spec_routes = spec.get('routes', [])
        if not isinstance(spec_routes, list):
            raise ConfigError(f'default_additional_ports slot {index}: routes must be a list')
        for route in spec_routes:
            if not isinstance(route, dict) or set(route) - {'path', 'exact', 'strip_path'} or 'path' not in route:
                raise ConfigError(f'default_additional_ports slot {index}: use path, optional exact and strip_path')
            exact = route.get('exact', False)
            strip = route.get('strip_path', False)
            if not isinstance(exact, bool) or not isinstance(strip, bool):
                raise ConfigError(f'default_additional_ports slot {index}: exact and strip_path must be booleans')
            path = normalize_route_path(route['path'], exact)
            key = (path.lower(), exact)
            if key in seen:
                raise ConfigError(f'default_additional_ports slot {index}: {path} already has a default route')
            seen.add(key)
            routes += 1
            if routes > MAX_DEFAULT_ROUTES:
                raise ConfigError(f'default_additional_ports: at most {MAX_DEFAULT_ROUTES} routes')


class ConfigError(Exception):
    pass


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + '\n'


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


def local_path(root, source):
    if not isinstance(source, str) or not source or '\\' in source:
        raise ConfigError(f'invalid local source: {source!r}')
    path = PurePosixPath(source)
    if path.is_absolute() or '..' in path.parts or str(path) != source:
        raise ConfigError(f'unsafe local source: {source!r}')
    result = root / source
    # Reject even internal symlinks so a checkout cannot silently change meaning.
    for part in [result, *result.parents]:
        if part == root.parent:
            break
        if part.is_symlink():
            raise ConfigError(f'symlink source: {source}')
    return result


def target_source(target):
    if not isinstance(target, str) or not target.startswith('/') or target == '/':
        raise ConfigError(f'invalid template path: {target!r}')
    source = 'rootfs/' + target[1:]
    if str(PurePosixPath(target)) != target or '..' in PurePosixPath(target).parts:
        raise ConfigError(f'unsafe template path: {target!r}')
    return source


def validation_details(error):
    """Expose allowlisted field names/codes, never server messages or values."""
    known_codes = {
        'validation_required', 'validation_invalid', 'validation_not_unique',
        'validation_length_out_of_range', 'validation_in_invalid',
        'validation_match_invalid', 'validation_min_greater_equal_than_required',
        'validation_max_less_equal_than_required',
    }
    try:
        body = error.read(65537)
        if len(body) > 65536:
            return ''
        response = json.loads(body)
        details = response.get('data', {})
        if not isinstance(details, dict):
            return ''
        rejected = []
        for field in sorted(details):
            if field not in MANAGED | {'definition', 'identity', 'password'}:
                continue
            spec = details[field]
            code = spec.get('code') if isinstance(spec, dict) else None
            rejected.append(field + (f' [{code}]' if code in known_codes else ''))
        return '; rejected fields: ' + ', '.join(rejected) if rejected else ''
    except (OSError, ValueError, TypeError, AttributeError):
        return ''
    finally:
        error.close()


def add_credential_arguments(parser):
    """Add the backend and superuser options shared by the command-line tools."""
    parser.add_argument('--url', default=os.environ.get('ANGELBASE_URL') or DEFAULT_URL,
                        help=f'backend origin (default: ANGELBASE_URL, else {DEFAULT_URL})')
    parser.add_argument('--email', default=os.environ.get('ANGELBASE_EMAIL') or None,
                        help='superuser email when ANGELBASE_TOKEN is unset (default: ANGELBASE_EMAIL)')
    parser.add_argument('--password-file', default=os.environ.get('ANGELBASE_PASSWORD_FILE') or None,
                        help='superuser password file (default: ANGELBASE_PASSWORD_FILE; otherwise prompt)')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep authenticated requests on the configured backend."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_api_opener = urllib.request.build_opener(_NoRedirect)


class API:
    def __init__(self, url, email=None, password_file=None):
        self.url = url.rstrip('/')
        parsed = urllib.parse.urlsplit(self.url)
        if not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.path or parsed.query or parsed.fragment:
            raise ConfigError('use a backend origin without credentials, path, query or fragment')
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1', '::1')):
            raise ConfigError('use HTTPS, or HTTP on localhost')
        self.token = os.environ.get('ANGELBASE_TOKEN', '')
        if not self.token:
            if not email:
                raise ConfigError('--email or ANGELBASE_EMAIL is required without ANGELBASE_TOKEN')
            if password_file:
                password = Path(password_file).read_text().rstrip('\r\n')
            else:
                password = getpass.getpass('Superuser password: ')
            self.token = self.request('POST', '/api/collections/_superusers/auth-with-password', {'identity': email, 'password': password})['token']

    def request(self, method, path, data=None, raw=False, icon=None):
        headers = {'Origin': self.url, 'User-Agent': 'angelbase-runtime-config/1'}
        if self.token:
            headers['Authorization'] = self.token
        body = None
        if data is not None:
            if icon is None:
                body = json.dumps(data).encode()
                headers['Content-Type'] = 'application/json'
            else:
                boundary = 'angelbase-' + os.urandom(16).hex()
                chunks = []
                for key, value in data.items():
                    value = json.dumps(value) if isinstance(value, (dict, list, bool)) or value is None else str(value)
                    chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
                filename, content = icon
                mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
                chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="icon"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode() + content + b'\r\n')
                chunks.append(f'--{boundary}--\r\n'.encode())
                body = b''.join(chunks)
                headers['Content-Type'] = 'multipart/form-data; boundary=' + boundary
        # GET is safe to repeat, and a short gateway or backend restart must not
        # end a sync that is waiting minutes for a template build.
        attempts = 1 + len(RETRY_DELAYS) if method == 'GET' else 1
        for attempt in range(attempts):
            final = attempt + 1 == attempts
            try:
                with _api_opener.open(urllib.request.Request(self.url + path, data=body, headers=headers, method=method), timeout=60) as response:
                    result = response.read()
                    return result if raw else json.loads(result)
            except urllib.error.HTTPError as error:
                if error.code in TRANSIENT_STATUS:
                    error.close()
                    if final:
                        retried = f' after {attempts} attempts' if attempts > 1 else ''
                        raise ConfigError(f'{method} {path}: HTTP {error.code}; no response from the backend{retried}; retry later') from None
                else:
                    # Server messages may include submitted values. Show only known
                    # field names and diagnostic codes, never raw error bodies.
                    details = validation_details(error)
                    raise ConfigError(f'{method} {path}: HTTP {error.code}{details}; check authentication/schema/record validation') from None
            except (urllib.error.URLError, TimeoutError):
                if final:
                    raise
            time.sleep(RETRY_DELAYS[attempt])

    def records(self, collection, sort='name'):
        result, page = [], 1
        while True:
            fields = '&fields=runtime,pool,version,status,definition_hash' if collection == 'runtime_versions' else ''
            data = self.request('GET', f'/api/collections/{collection}/records?perPage=500&sort={sort}&page={page}{fields}')
            result.extend(data['items'])
            if page >= data['totalPages']:
                return result
            page += 1

    def schema(self):
        schema = self.request('GET', '/api/collections/runtimes')
        actual = {f['name'] for f in schema['fields']} - SYSTEM
        if actual - MANAGED or (MANAGED - OPTIONAL) - actual:
            raise ConfigError(f'runtime schema differs: unhandled={sorted(actual - MANAGED)}, missing={sorted(MANAGED - actual)}; update runtime.py before exporting/applying')
        return schema

    def icon(self, record):
        if not record.get('icon'):
            return None
        name = urllib.parse.quote(record['icon'], safe='')
        collection = record.get('collectionId', 'runtimes')
        return self.request('GET', f'/api/files/{collection}/{record["id"]}/{name}', raw=True)


def index(records):
    result = {}
    for record in records:
        if record['name'] in result:
            raise ConfigError('duplicate record name: ' + record['name'])
        result[record['name']] = record
    return result


def write_record(root, record, runtimes, pools, icon):
    name = record['name']
    if not NAME.fullmatch(name):
        raise ConfigError(f'invalid runtime name: {name}')
    tree = root / name
    tree.mkdir()
    def write(source, content):
        path = local_path(tree, source)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    runtime = {key: record[key] for key in sorted(FIELDS) if key in record}
    runtime['parent'] = runtimes[runtime['parent']] if runtime['parent'] else ''
    runtime['pools'] = [pools[pool] for pool in runtime['pools']]
    manifest = {'format': 1, 'runtime': runtime, 'files': [], 'setup_commands': [], 'text': {}, 'icon': None}
    seen = set()
    for entry in record.get('files') or []:
        source = target_source(entry['path'])
        if source in seen:
            raise ConfigError(f'{name}: duplicate file path {entry["path"]}')
        seen.add(source)
        write(source, entry['contents'].encode('utf-8'))
        spec = {key: value for key, value in entry.items() if key != 'contents'}
        if set(spec) - {'path', 'mode', 'owner'}:
            raise ConfigError(f'{name}: unknown file metadata')
        spec['source'] = source
        manifest['files'].append(spec)
    # null and [] have different definition hashes; retain the original shape.
    if record.get('files') is None:
        manifest['files'] = None
    commands = record.get('setup_commands')
    pins = [SETUP_PIN.match(command) for command in commands or []]
    if pins and all(pin and pin.groups() == pins[0].groups() for pin in pins) and pins[0][1] == runtime.get('version'):
        if pins[0][2]:
            manifest['sha256'] = pins[0][2]
        commands = [command[pin.end():] for command, pin in zip(commands, pins)]
    elif commands and runtime.get('version'):
        manifest['render_version'] = False
    for number, command in enumerate(commands or []):
        source = f'setup/{number:03d}.sh'
        write(source, command.encode('utf-8'))
        manifest['setup_commands'].append(source)
    if record.get('setup_commands') is None:
        manifest['setup_commands'] = None
    for field, source in TEXT.items():
        if runtime.get(field):
            write(source, runtime.pop(field).encode('utf-8'))
            manifest['text'][field] = source
    if icon is not None:
        suffix = Path(record['icon']).suffix.lower()
        if suffix not in ('.svg', '.png', '.webp'):
            raise ConfigError(f'{name}: unsupported icon extension')
        manifest['icon'] = 'icon' + suffix
        write(manifest['icon'], icon)
    write('runtime.json', dump(manifest).encode('utf-8'))


def load_record(tree):
    manifest = read_json(tree / 'runtime.json')
    if set(manifest) - {'sha256', 'render_version'} != {'format', 'runtime', 'files', 'setup_commands', 'text', 'icon'} or manifest['format'] != 1:
        raise ConfigError(f'{tree}: unsupported manifest shape/version')
    runtime = manifest['runtime'].copy()
    for field, source in manifest['text'].items():
        if field not in TEXT or field in runtime:
            raise ConfigError(f'{tree}: invalid/duplicate external text field {field}')
        runtime[field] = local_path(tree, source).read_bytes().decode('utf-8')
    if set(runtime) - FIELDS or (FIELDS - OPTIONAL) - set(runtime):
        raise ConfigError(f'{tree}: runtime fields differ: missing={sorted(FIELDS-set(runtime))}, unknown={sorted(set(runtime)-FIELDS)}')
    if 'ondemand' in runtime:
        if not isinstance(runtime['ondemand'], bool):
            raise ConfigError(f'{tree}: ondemand must be a boolean')
        if runtime['base'] and runtime['ondemand']:
            raise ConfigError(f'{tree}: base runtimes cannot enable ondemand')
    if runtime['name'] != tree.name or not NAME.fullmatch(tree.name):
        raise ConfigError(f'{tree}: name must match directory (renames require explicit database migration)')
    if not isinstance(runtime['pools'], list) or not all(isinstance(p, str) for p in runtime['pools']):
        raise ConfigError(f'{tree}: pools must be names')
    if not isinstance(runtime['parent'], str):
        raise ConfigError(f'{tree}: parent must be a name or empty string')
    if runtime.get('default_additional_ports') not in (None, ''):
        validate_default_ports(runtime['default_additional_ports'], runtime.get('default_port'))
    for field in ('files', 'setup_commands'):
        if manifest[field] is not None and not isinstance(manifest[field], list):
            raise ConfigError(f'{tree}: {field} must be an array or null')
    files = [] if manifest['files'] is not None else None
    seen = set()
    for spec in manifest['files'] or []:
        if set(spec) - {'path', 'source', 'mode', 'owner'} or not {'path', 'source'} <= set(spec):
            raise ConfigError(f'{tree}: invalid file metadata')
        target_source(spec['path'])
        if spec['path'] in seen:
            raise ConfigError(f'{tree}: duplicate template path')
        seen.add(spec['path'])
        entry = {key: value for key, value in spec.items() if key != 'source'}
        entry['contents'] = local_path(tree, spec['source']).read_bytes().decode('utf-8')
        files.append(entry)
    runtime['files'] = files
    commands = manifest['setup_commands']
    version = runtime.get('version', '')
    if not isinstance(version, str) or (version and not re.fullmatch(VERSION, version)):
        raise ConfigError(f'{tree}: invalid runtime version')
    sha256 = manifest.get('sha256')
    render = manifest.get('render_version', True)
    if not isinstance(render, bool):
        raise ConfigError(f'{tree}: render_version must be a boolean')
    if 'sha256' in manifest and (not render or not version or not commands or not isinstance(sha256, str) or not re.fullmatch(SHA256, sha256)):
        raise ConfigError(f'{tree}: sha256 requires a version, a setup script and a lowercase SHA-256 digest')
    preamble = f"# angelbase runtime pin\nexport VERSION='{version}'\n" if version and render else ''
    if sha256:
        preamble += f"export VERSION_SHA256='{sha256}'\n"
    runtime['setup_commands'] = None if commands is None else [preamble + local_path(tree, source).read_bytes().decode('utf-8') for source in commands]
    source = manifest['icon']
    icon = None
    if source is not None:
        path = local_path(tree, source)
        if path.suffix not in ('.svg', '.png', '.webp') or path.name != 'icon' + path.suffix:
            raise ConfigError(f'{tree}: icon must be icon.svg, icon.png, or icon.webp')
        icon = (path.name, path.read_bytes())
    return runtime, icon


def load_catalog(root):
    if root.is_symlink():
        raise ConfigError(f'{root}: runtime/catalog directory must not be a symlink')
    if (root / 'runtime.json').is_file():
        return [load_record(root)]
    configs = []
    for tree in sorted(root.iterdir()):
        if tree.name.startswith('.') or not tree.is_dir():
            continue
        if tree.is_symlink() or not (tree / 'runtime.json').is_file():
            raise ConfigError(f'{tree}: expected a runtime directory with runtime.json')
        configs.append(load_record(tree))
    if not configs:
        raise ConfigError(f'{root}: no runtime manifests found')
    index([record for record, _ in configs])
    return configs


def pull(api, destination):
    if destination.exists():
        raise ConfigError('destination exists; export to a fresh directory and compare before replacing')
    api.schema()
    runtimes = api.records('runtimes')
    pools = api.records('runner_pools')
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.runtime-export-', dir=destination.parent))
    try:
        names = {r['id']: r['name'] for r in runtimes}
        pool_names = {p['id']: p['name'] for p in pools}
        for record in runtimes:
            write_record(temporary, record, names, pool_names, api.icon(record))
        load_catalog(temporary)
        temporary.rename(destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    print(f'Exported {len(runtimes)} runtimes to {destination}')


def plan(api, configs):
    schema = api.schema()
    fields = {f['name'] for f in schema['fields']} - SYSTEM - {'icon'}
    for record, _ in configs:
        if 'ondemand' in fields:
            record.setdefault('ondemand', False)
        if 'version' in fields and 'version' not in record:
            record['version'] = ''
        if 'version' not in fields and record.get('version') == '':
            record.pop('version', None)
        if 'skill' in fields and 'skill' not in record:
            record['skill'] = ''
        if 'skill' not in fields and record.get('skill') == '':
            record.pop('skill', None)
        if 'client_ip_header' in fields and 'client_ip_header' not in record:
            record['client_ip_header'] = ''
        if 'client_ip_header' not in fields and record.get('client_ip_header') == '':
            record.pop('client_ip_header', None)
        if 'default_additional_ports' in fields and 'default_additional_ports' not in record:
            record['default_additional_ports'] = None
        if record.get('default_additional_ports') == '':
            record['default_additional_ports'] = None
        if 'default_additional_ports' not in fields and record.get('default_additional_ports') is None:
            record.pop('default_additional_ports', None)
        if set(record) != fields:
            raise ConfigError(f'{record["name"]}: manifest and target schema fields differ; export from this target first')
    existing = index(api.records('runtimes'))
    pools = index(api.records('runner_pools'))
    local = index([record for record, _ in configs])
    changes = []
    # Validate all references before any writes. Only one level of inheritance.
    for record, icon in configs:
        for pool in record['pools']:
            if pool not in pools:
                raise ConfigError(f'{record["name"]}: unknown pool {pool}')
        parent = record['parent']
        if parent:
            base = local.get(parent, existing.get(parent))
            if not base or not base['base'] or not base['enabled'] or record['base']:
                raise ConfigError(f'{record["name"]}: parent must be an enabled base')
        old = existing.get(record['name'])
        if old and old['base'] != record['base']:
            raise ConfigError(f'{record["name"]}: base kind cannot change on an existing runtime')
        comparable = record.copy()
        comparable['pools'] = [pools[name]['id'] for name in record['pools']]
        comparable['parent'] = existing[parent]['id'] if parent in existing else parent
        fields = sorted(key for key, value in comparable.items() if old is None or value != old.get(key))
        if old is None or (icon[1] if icon else None) != api.icon(old):
            fields.append('icon')
        if fields:
            changes.append((record, icon, old, fields))
    return changes, existing, pools


def apply(api, changes, existing, pools):
    # Bases first on creation; expansion before children, contraction after them.
    def order(change):
        record, _, old, _ = change
        if not record['base']:
            return 1
        removing = old and (not record['enabled'] or not set(old['pools']) <= {pools[n]['id'] for n in record['pools']})
        return 2 if removing else 0
    for record, icon, old, fields in sorted(changes, key=order):
        payload = record.copy()
        payload['pools'] = [pools[name]['id'] for name in record['pools']]
        parent = record['parent']
        payload['parent'] = existing[parent]['id'] if parent else ''
        # Send only changes. Preserve runtime IDs and all operational records.
        payload = {key: value for key, value in payload.items() if key in fields}
        changed_icon = 'icon' in fields
        if changed_icon and icon is None:
            payload['icon'] = ''
        path = '/api/collections/runtimes/records'
        if old:
            path += '/' + old['id']
        saved = api.request('PATCH' if old else 'POST', path, payload, icon=icon if changed_icon else None)
        existing[record['name']] = saved
        print(f'Applied {record["name"]}', flush=True)


def sync(api, configs, changes, existing, pools):
    changed = {record['name'] for record, *_ in changes}
    parents = {record['parent'] for record, *_ in changes if record['enabled'] and record['parent']}
    shrinking = {r['name'] for r, _, old, _ in changes if r['base'] and old and
                 not set(old['pools']) <= {pools[name]['id'] for name in r['pools']}}
    deadline = time.monotonic() + 45 * 60

    def wait(records, *, before_write=False):
        if not records:
            return
        while True:
            rows = api.records('runtime_versions', sort='-version,id')
            # Preserve newest-first ordering within each runtime/pool.
            by_pool = {}
            for row in rows:
                by_pool.setdefault((row['runtime'], row['pool']), []).append(row)
            pending = []
            for record in records:
                for pool in record['pools']:
                    builds = by_pool.get((record['id'], pool), ())
                    if before_write:
                        if any(v['status'] in ('queued', 'building') for v in builds):
                            pending.append(record['name'])
                        continue
                    build = next((v for v in builds if v['definition_hash'] == record['definition_hash'] and v['status'] != 'retired'), None)
                    if build and build['status'] == 'failed':
                        raise ConfigError(f'{record["name"]}: template v{build["version"]} failed in pool {pool}')
                    if not build or build['status'] != 'ready':
                        pending.append(record['name'])
            if not pending:
                return
            if time.monotonic() >= deadline:
                raise ConfigError(f'timed out waiting for template builds: {", ".join(sorted(set(pending)))}')
            time.sleep(15)

    phases = (
        lambda r: r['base'] and r['enabled'] and r['name'] not in shrinking,
        lambda r: not r['base'],
        lambda r: r['base'] and (not r['enabled'] or r['name'] in shrinking),
    )
    for select in phases:
        batch = [change for change in changes if select(change[0])]
        wait([old for _, _, old, _ in batch if old], before_write=True)
        apply(api, batch, existing, pools)
        wait([existing[r['name']] for r, _ in configs if select(r) and r['enabled'] and
              (r.get('version') or r['name'] in changed or r['name'] in parents)])


def rebase(directory, base_name, dry_run=False):
    """Change local parents only, validating the complete batch before writing."""
    if (directory / 'runtime.json').is_file():
        raise ConfigError('rebase requires a catalog directory, not a single runtime')
    configs = load_catalog(directory)
    records = index([record for record, _ in configs])
    base = records.get(base_name)
    if not base or base['base'] is not True or base['enabled'] is not True:
        raise ConfigError(f'{base_name}: target must be an enabled base in this catalog')
    changes = []
    for record, _ in configs:
        if not isinstance(record['base'], bool):
            raise ConfigError(f'{record["name"]}: base must be a boolean')
        if record['base']:
            continue
        if not set(record['pools']) <= set(base['pools']):
            raise ConfigError(f'{record["name"]}: pools are not all available on {base_name}; no files changed')
        if record['freebsd_release']:
            raise ConfigError(f'{record["name"]}: a child must not set freebsd_release; no files changed')
        if record['parent'] != base_name:
            path = directory / record['name'] / 'runtime.json'
            manifest = read_json(path)
            manifest['runtime']['parent'] = base_name
            changes.append((path, record, dump(manifest)))
    for path, record, contents in changes:
        print(f'{record["name"]}: {record["parent"] or "<none>"} -> {base_name}')
        if not dry_run:
            fd, temporary = tempfile.mkstemp(prefix='.runtime-rebase-', dir=path.parent)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    output.write(contents)
                os.chmod(temporary, path.stat().st_mode & 0o7777)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
    print(f'{len(changes)} runtime(s) {"would be updated" if dry_run else "updated"}; base definitions unchanged; local files only')
    return len(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['pull', 'validate', 'plan', 'apply', 'sync', 'rebase'])
    parser.add_argument('directory', type=Path, help='catalog or single runtime directory; pull uses a new export destination')
    parser.add_argument('base', nargs='?', help='target base name, required for rebase')
    parser.add_argument('--dry-run', action='store_true', help='preview local rebase changes without writing')
    add_credential_arguments(parser)
    parser.add_argument('--write', action='store_true', help='required to apply changes')
    args = parser.parse_args()
    if args.command == 'rebase' and not args.base:
        parser.error('rebase requires a target base name')
    if args.command != 'rebase' and (args.base or args.dry_run):
        parser.error('the base argument and --dry-run are only valid with rebase')
    try:
        if args.command == 'rebase':
            rebase(args.directory, args.base, args.dry_run)
            return 0
        if args.command == 'validate':
            print(f'Validated {len(load_catalog(args.directory))} runtime definitions')
            return 0
        configs = None if args.command == 'pull' else load_catalog(args.directory)
        api = API(args.url, args.email, args.password_file)
        if args.command == 'pull':
            pull(api, args.directory)
        else:
            changes, existing, pools = plan(api, configs)
            for record, _, old, fields in changes:
                print(f'{"UPDATE" if old else "CREATE"} {record["name"]}: {", ".join(fields)}')
            print(f'{len(changes)} change(s); remote runtimes absent locally are retained')
            if args.command in ('apply', 'sync') and not args.write:
                raise ConfigError(f'{args.command} requires --write; no changes made')
            if args.command == 'apply':
                apply(api, changes, existing, pools)
            elif args.command == 'sync':
                sync(api, configs, changes, existing, pools)
        return 0
    except (ConfigError, OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
