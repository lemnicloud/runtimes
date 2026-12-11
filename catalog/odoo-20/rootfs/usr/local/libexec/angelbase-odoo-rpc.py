#!/usr/local/odoo-20/venv/bin/python
"""Odoo connection configuration and startup preparation.

Runs as UID 1000. The runtime owns only the PostgreSQL connection and the
database-manager password; Odoo's database manager creates the database and
administrator. Passwords are never returned and never enter argv.
"""
import fcntl
import json
import math
import os
import re
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path('/srv/.odoo')
STATE = ROOT / '.angelbase-odoo.json'
CONF = ROOT / 'odoo.conf'
LOCK = ROOT / '.angelbase-odoo.lock'
DEFAULT_PORT = 8069
MAX_REQUEST = 262144
DEFAULT_LIMIT_TIME_REAL = 120
# Odoo kills an HTTP worker once a request runs limit_time_real seconds, and
# treats 0 as an immediate timeout rather than no limit, so keep a floor.
MIN_LIMIT_TIME_REAL = 30
MAX_LIMIT_TIME_REAL = 86400
# The runtime's minimum memory (runtime.json min_memory_mb), used when the cell
# does not report its own reservation.
FALLBACK_MEMORY_MB = 1024
# Odoo's deployment guide sizes each worker process at about 325 MB: 80% light
# requests near 150 MB and 20% heavy ones near 1 GB (0.8*150 + 0.2*1024).
PROCESS_MEMORY_MB = 325
# Odoo measures limit_memory_soft against virtual size, which on FreeBSD also
# counts mapped libraries and allocator reservations. Below this a worker
# would recycle after nearly every request and reload its registry each time.
MIN_LIMIT_MEMORY_SOFT_MB = 512
# PostgreSQL connections one Odoo instance may open across all its pools.
DB_CONNECTION_BUDGET = 32
MIN_DB_MAXCONN = 2
ENDPOINT = re.compile(r'^(?:\[([^\]]+)\]|([A-Za-z0-9._-]+)):([1-9][0-9]{0,4})$')
HASH_LINE = re.compile(r'^\s*admin_passwd\s*=\s*(\S.*?)\s*$', re.MULTILINE)


class Failure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _fail(code, message):
    raise Failure(code, message)


def _ensure_root():
    try:
        st = ROOT.lstat()
    except OSError:
        _fail('storage_unavailable', 'Attach a writable volume at .odoo.')
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or not os.access(ROOT, os.W_OK | os.X_OK):
        _fail('storage_unavailable', 'Attach a writable volume at .odoo.')


def _read_text(path, limit):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        _fail('storage_unavailable', 'The Odoo configuration cannot be read.')
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        _fail('storage_invalid', 'The Odoo configuration is not a regular file.')
    if limit and st.st_size > limit:
        _fail('storage_invalid', 'The Odoo configuration is too large.')
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        _fail('storage_invalid', 'The Odoo configuration cannot be read.')


def _read_state():
    body = _read_text(STATE, 16384)
    if body is None:
        return None
    if stat.S_IMODE(STATE.lstat().st_mode) & 0o077:
        _fail('storage_invalid', 'The Odoo configuration permissions are too broad.')
    try:
        value = json.loads(body)
    except ValueError:
        _fail('storage_invalid', 'The Odoo configuration is invalid.')
    if not isinstance(value, dict) or value.get('format') != 1:
        _fail('storage_invalid', 'The Odoo configuration is invalid.')
    return value


def _read_conf():
    return _read_text(CONF, 65536)


def _admin_hash():
    try:
        conf = _read_conf()
    except Failure:
        conf = None
    if conf:
        match = HASH_LINE.search(conf)
        if match and match.group(1):
            return match.group(1)
    try:
        state = _read_state()
    except Failure:
        state = None
    if state and isinstance(state.get('manager_password_hash'), str) and state['manager_password_hash']:
        return state['manager_password_hash']
    return ''


def _port():
    value = os.environ.get('PORT', str(DEFAULT_PORT))
    if not re.fullmatch(r'[0-9]{1,5}', value or ''):
        _fail('configuration_invalid', 'PORT must be a number.')
    port = int(value)
    if port < 1024 or port > 65535:
        _fail('configuration_invalid', 'PORT must be between 1024 and 65535.')
    return port


def _endpoint(value):
    if not isinstance(value, str) or not value or len(value) > 512 or any(ord(c) < 0x20 for c in value):
        _fail('validation_failed', 'Choose a PostgreSQL service or a valid host:port endpoint.')
    match = ENDPOINT.fullmatch(value)
    if not match:
        _fail('validation_failed', 'Choose a PostgreSQL service or a valid host:port endpoint.')
    host = match.group(1) or match.group(2)
    port = int(match.group(3))
    if port > 65535:
        _fail('validation_failed', 'The database port must be between 1 and 65535.')
    if match.group(1):
        import ipaddress
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            _fail('validation_failed', 'The IPv6 database address is invalid.')
    return host, port


def _text(value, label, maximum, minimum=1):
    if not isinstance(value, str) or len(value) < minimum or len(value) > maximum:
        _fail('validation_failed', f'Check the {label}.')
    if value != value.strip() or any(ord(c) < 0x20 or ord(c) == 0x7f for c in value):
        _fail('validation_failed', f'Check the {label}.')
    return value


def _password(value, label, minimum=1):
    if not isinstance(value, str) or len(value) < minimum or len(value) > 1024:
        _fail('validation_failed', f'Check the {label}.')
    if value != value.strip() or any(ord(c) < 0x20 or ord(c) == 0x7f for c in value):
        _fail('validation_failed', f'The {label} must be a single line without surrounding spaces.')
    return value


def _connect(host, port, user, password):
    try:
        import psycopg2
    except Exception:
        _fail('runtime_invalid', 'The PostgreSQL client library is not available.')
    for database in ('postgres', 'template1'):
        try:
            conn = psycopg2.connect(
                host=host, port=port, user=user, password=password,
                dbname=database, connect_timeout=3, application_name='angelbase-odoo-setup',
            )
        except Exception:
            continue
        try:
            with conn.cursor() as cur:
                cur.execute('SHOW server_version_num')
                version = int(cur.fetchone()[0])
            if version < 120000:
                _fail('unsupported_database', 'Odoo requires PostgreSQL 12 or newer.')
            return
        finally:
            conn.close()
    _fail('connection_failed', 'Could not connect to PostgreSQL. Check the service, username and password.')


def _hash_password(password):
    try:
        from passlib.context import CryptContext
    except Exception:
        _fail('runtime_invalid', 'The password hashing library is not available.')
    context = CryptContext(schemes=['pbkdf2_sha512'], pbkdf2_sha512__rounds=600000)
    return context.hash(password)


def _atomic_write(path, body, mode=0o600):
    parent = path.parent
    try:
        fd, temporary = tempfile.mkstemp(prefix='.angelbase.', dir=parent)
    except OSError:
        _fail('storage_unavailable', 'The Odoo configuration cannot be written.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except OSError:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        _fail('storage_unavailable', 'The Odoo configuration cannot be written.')


@contextmanager
def _locked():
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        _fail('storage_unavailable', 'The Odoo configuration lock cannot be created.')
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _fail('busy', 'Another Odoo setup operation is active. Retry when it completes.')
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _cpu():
    # Fractional reserved CPUs (for example 0.5 or 1.5), or None when the cell
    # does not report a valid reservation. Never the host's CPU count.
    raw = os.environ.get('ANGEL_CPU', '').strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _memory_mb():
    # Reserved memory in MiB, or None when the cell does not report it.
    raw = os.environ.get('ANGEL_MEMORY', '').strip()
    if not re.fullmatch(r'[0-9]{1,9}', raw):
        return None
    value = int(raw)
    return value if value > 0 else None


def _gevent_port():
    # Slot 1 is the runtime's websocket listener. Without it, no gevent worker.
    raw = os.environ.get('ADDITIONAL_PORT_1', '').strip()
    if raw.isdigit():
        port = int(raw)
        if 1 <= port <= 65535:
            return port
    return 0


def _other_processes(gevent_port):
    # Worker processes beside the HTTP workers: one cron worker
    # (max_cron_threads = 1) and the gevent worker when slot 1 is set. The
    # prefork master loads no registry and is not counted.
    return 1 + (1 if gevent_port else 0)


def _workers(gevent_port):
    cpu = _cpu()
    memory = _memory_mb()
    if cpu is None or memory is None:
        # Without the cell's reservation, run one HTTP worker.
        return 1
    others = _other_processes(gevent_port)
    # Two prefork HTTP workers per reserved CPU, capped by how many ~325 MB
    # processes fit in the cell beside the cron and gevent workers, and by
    # the connection budget at the minimum pool size.
    by_cpu = int(cpu * 2)
    by_memory = memory // PROCESS_MEMORY_MB - others
    by_connections = DB_CONNECTION_BUDGET // MIN_DB_MAXCONN - others
    return max(1, min(by_cpu, by_memory, by_connections))


def _memory_limits(workers, gevent_port):
    # Per-process limits in bytes. Each HTTP, cron and gevent worker gets an
    # equal share of the cell, so Odoo recycles a worker after its request
    # before the workers together reach the cell's cap. The hard limit keeps
    # Odoo's default 5:4 ratio to the soft limit (2560:2048 MB); upstream
    # applies it only on Linux, so on FreeBSD the soft limit is what recycles.
    memory = _memory_mb() or FALLBACK_MEMORY_MB
    share = memory // (workers + _other_processes(gevent_port))
    soft = max(MIN_LIMIT_MEMORY_SOFT_MB, share)
    hard = soft * 5 // 4
    return soft * 1024 * 1024, hard * 1024 * 1024


def _db_maxconn(workers, gevent_port):
    # Keep one Odoo instance's PostgreSQL connections under a fixed budget.
    # Every HTTP, gevent and cron process has its own pool, so more workers
    # mean fewer connections per pool. _workers keeps this at the minimum or
    # above.
    pools = workers + _other_processes(gevent_port)
    return max(MIN_DB_MAXCONN, min(8, DB_CONNECTION_BUDGET // pools))


def _limit_time_real(state):
    value = state.get('limit_time_real', DEFAULT_LIMIT_TIME_REAL)
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = DEFAULT_LIMIT_TIME_REAL
    if value > MAX_LIMIT_TIME_REAL:
        value = DEFAULT_LIMIT_TIME_REAL
    # A value saved before the floor existed (such as 0) would kill every HTTP
    # worker; raise it so the service starts.
    return max(MIN_LIMIT_TIME_REAL, value)


def _conf_text(state, manager_hash):
    host, port = _endpoint(state.get('database'))
    user = _text(state.get('database_user'), 'database user', 63)
    password = _password(state.get('database_password'), 'database password')
    service_port = _port()
    gevent_port = _gevent_port()
    workers = _workers(gevent_port)
    db_maxconn = _db_maxconn(workers, gevent_port)
    memory_soft, memory_hard = _memory_limits(workers, gevent_port)
    lines = [
        '# Generated by the AngelBase Odoo runtime. Do not edit this file;',
        '# it is rewritten from Actions and on every service start.',
        '[options]',
        'addons_path = /srv,/usr/local/odoo-20/src/odoo/addons,/usr/local/odoo-20/venv/lib/python3.12/site-packages/odoo/addons',
        'data_dir = /srv/.odoo',
        f'db_host = {host}',
        f'db_port = {port}',
        f'db_user = {user}',
        f'db_password = {password}',
        f'admin_passwd = {manager_hash}',
        'http_interface = 0.0.0.0',
        f'http_port = {service_port}',
        'proxy_mode = True',
        'limit_time_cpu = 86400',
        f'limit_time_real = {_limit_time_real(state)}',
        'limit_time_real_cron = 86400',
        f'limit_memory_soft = {memory_soft}',
        f'limit_memory_hard = {memory_hard}',
        f'workers = {workers}',
        'max_cron_threads = 1',
        f'gevent_workers = {1 if gevent_port else 0}',
    ]
    if gevent_port:
        lines.append(f'gevent_port = {gevent_port}')
    lines.extend([
        f'db_maxconn = {db_maxconn}',
        'list_db = True',
        '',
    ])
    return '\n'.join(lines)


def status():
    try:
        _ensure_root()
        state = _read_state()
        manager_set = bool(_admin_hash())
    except Failure:
        return {'configured': False, 'admin_passwd_set': False}
    return {
        'configured': bool(state and state.get('database') and state.get('database_user') and state.get('database_password')),
        'admin_passwd_set': manager_set,
    }


def read():
    try:
        _ensure_root()
        state = _read_state() or {}
    except Failure:
        state = {}
    values = {}
    for key in ('database', 'database_user'):
        value = state.get(key)
        if isinstance(value, str) and value:
            values[key] = value
    fields = {}
    if isinstance(state.get('database_password'), str) and state['database_password']:
        fields['database_password'] = {'is_set': True}
    return {'protocol': 1, 'values': values, 'fields': fields}


def read_manager():
    # The conf hash wins over state: Odoo's database manager rotates it there.
    is_set = bool(_admin_hash())
    return {'protocol': 1, 'values': {}, 'fields': {'manager_password': {'is_set': is_set}}}


def configure(request):
    values = request.get('values') if isinstance(request, dict) else None
    if not isinstance(values, dict):
        _fail('validation_failed', 'Check the database connection fields.')
    endpoint = _text(values.get('database'), 'database host', 512)
    host, port = _endpoint(endpoint)
    user = _text(values.get('database_user'), 'database user', 63)
    password = _password(values.get('database_password'), 'database password')
    _connect(host, port, user, password)
    with _locked():
        _ensure_root()
        previous = _read_state() or {}
        # Conf wins over state (see read_manager); writing it back syncs state.
        manager_hash = _admin_hash()
        state = {
            'format': 1,
            'database': endpoint,
            'database_user': user,
            'database_password': password,
        }
        if isinstance(manager_hash, str) and manager_hash:
            state['manager_password_hash'] = manager_hash
        if 'limit_time_real' in previous:
            state['limit_time_real'] = previous['limit_time_real']
        _atomic_write(STATE, json.dumps(state, separators=(',', ':')) + '\n')
        if isinstance(manager_hash, str) and manager_hash:
            _atomic_write(CONF, _conf_text(state, manager_hash) + '\n')
    return {'ok': True, 'message': 'Database connection saved.'}


def configure_manager(request):
    values = request.get('values') if isinstance(request, dict) else None
    if not isinstance(values, dict):
        _fail('validation_failed', 'Check the database manager password.')
    password = _password(values.get('manager_password'), 'database manager password', 8)
    manager_hash = _hash_password(password)
    with _locked():
        _ensure_root()
        state = _read_state()
        if not state or not state.get('database') or not state.get('database_user') or not state.get('database_password'):
            _fail('setup_required', 'Connect the database in Actions first.')
        state['manager_password_hash'] = manager_hash
        _atomic_write(STATE, json.dumps(state, separators=(',', ':')) + '\n')
        _atomic_write(CONF, _conf_text(state, manager_hash) + '\n')
    return {'ok': True, 'message': 'Database manager password saved.'}


def read_server():
    try:
        state = _read_state() or {}
    except Failure:
        state = {}
    return {'protocol': 1, 'values': {'limit_time_real': _limit_time_real(state)}, 'fields': {}}


def configure_server(request):
    values = request.get('values') if isinstance(request, dict) else None
    if not isinstance(values, dict):
        _fail('validation_failed', 'Check the server settings.')
    value = values.get('limit_time_real')
    if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) != int(value):
        _fail('validation_failed', 'Check the request timeout.')
    value = int(value)
    if not MIN_LIMIT_TIME_REAL <= value <= MAX_LIMIT_TIME_REAL:
        _fail('validation_failed', f'The request timeout must be between {MIN_LIMIT_TIME_REAL} and {MAX_LIMIT_TIME_REAL} seconds.')
    with _locked():
        _ensure_root()
        state = _read_state()
        if not state:
            _fail('setup_required', 'Open Connect database in Actions first.')
        manager_hash = _admin_hash()
        if not manager_hash:
            _fail('manager_password_required', 'Open Connect database in Actions to set the database manager password.')
        state['limit_time_real'] = value
        _atomic_write(STATE, json.dumps(state, separators=(',', ':')) + '\n')
        _atomic_write(CONF, _conf_text(state, manager_hash) + '\n')
    return {'ok': True, 'message': 'Server settings saved.'}


def prepare():
    with _locked():
        _ensure_root()
        state = _read_state()
        if not state:
            _fail('setup_required', 'Open Connect database in Actions first.')
        manager_hash = _admin_hash()
        if not manager_hash:
            _fail('manager_password_required', 'Open Connect database in Actions to set the database manager password.')
        _atomic_write(CONF, _conf_text(state, manager_hash) + '\n')
    return {'ok': True}


def main():
    if os.geteuid() != 1000:
        return 1
    method = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        body = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(body) > MAX_REQUEST:
            _fail('invalid_request', 'The request is too large.')
        request = json.loads(body.decode('utf-8')) if body.strip() else {}
        if not isinstance(request, dict):
            _fail('invalid_request', 'The request is invalid.')
        if method == 'status':
            result = status()
        elif method == 'read':
            result = read()
        elif method == 'read_server':
            result = read_server()
        elif method == 'read_manager':
            result = read_manager()
        elif method == 'configure':
            result = configure(request)
        elif method == 'configure_manager':
            result = configure_manager(request)
        elif method == 'configure_server':
            result = configure_server(request)
        elif method == 'prepare':
            result = prepare()
        else:
            _fail('invalid_method', 'The Odoo operation is not supported.')
    except Failure as error:
        result = {'ok': False, 'code': error.code, 'message': error.message}
        if method == 'prepare':
            print(json.dumps(result, separators=(',', ':')))
            return 1
    except Exception:
        result = {'ok': False, 'code': 'operation_failed', 'message': 'The Odoo operation could not complete. Check application state before retrying.'}
        if method == 'prepare':
            print(json.dumps(result, separators=(',', ':')))
            return 1
    print(json.dumps(result, separators=(',', ':')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
