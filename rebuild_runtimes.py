#!/usr/bin/env python3
"""Queue a fresh template build for each runtime in a schedule file.

Scheduling is intentionally separate from the catalog. A runtime opts in by
name in `weekly-rebuilds.json`; setting the hidden `rebuild` field queues a
version at the current definition without changing that definition. The backend
stores the field as false again in the same save.
"""

import argparse
import json
import sys
from pathlib import Path

from runtime import API, ConfigError

WEEKLY = Path(__file__).resolve().parent / 'weekly-rebuilds.json'


def load_names(path):
    try:
        names = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ConfigError(f'{path}: {error}') from error
    if not isinstance(names, list) or not all(isinstance(name, str) and name for name in names):
        raise ConfigError(f'{path}: expected an array of runtime names')
    if len(names) != len(set(names)):
        raise ConfigError(f'{path}: duplicate runtime name')
    return names


def queue_rebuilds(api, names, dry_run=False):
    records = {record['name']: record for record in api.records('runtimes')}
    missing = [name for name in names if name not in records]
    if missing:
        raise ConfigError('unknown runtime: ' + ', '.join(missing))
    disabled = [name for name in names if not records[name].get('enabled')]
    if disabled:
        raise ConfigError('disabled runtime: ' + ', '.join(disabled))
    poolless = [name for name in names if not records[name].get('pools')]
    if poolless:
        raise ConfigError('runtime has no pools: ' + ', '.join(poolless))
    for name in names:
        if dry_run:
            print(f'{name}: would queue a rebuild')
            continue
        api.request('PATCH', f'/api/collections/runtimes/records/{records[name]["id"]}', {'rebuild': True})
        print(f'{name}: rebuild queued')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('schedule', nargs='?', type=Path, default=WEEKLY,
                        help='JSON array of runtime names (default: %(default)s)')
    parser.add_argument('--url', default='https://angelbase.ai.id')
    parser.add_argument('--email', default='syahrial@lemniskett.moe',
                        help='superuser email (default: %(default)s)')
    parser.add_argument('--password-file', help='password file (default: ../passwd relative to the working directory, if present; otherwise prompt)')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        names = load_names(args.schedule)
        if not names:
            print('No runtimes to rebuild.')
            return 0
        api = API(args.url, args.email, args.password_file)
        queue_rebuilds(api, names, args.dry_run)
    except (ConfigError, OSError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
