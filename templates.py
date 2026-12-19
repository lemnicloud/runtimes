#!/usr/bin/env python3
"""Keep the platform's service templates in step with templates/.

A service template creates several connected services from the console. Each one is
templates/<name>/template.json. validate is offline and checks every step against the
runtimes in catalog/. plan is read-only. apply requires --write.

Only definitions are written. A new template arrives switched off; operators set
enabled and sort_order in the backend, and apply never changes them.
Credentials are the same as for runtime.py.
"""
import argparse
from pathlib import Path
import re
import sys
import urllib.error

from runtime import API, NAME, ConfigError, add_credential_arguments, index, read_json

ROOT = Path(__file__).resolve().parent
COLLECTION = '/api/collections/service_templates/records'


def load_templates(root):
    if root.is_symlink() or not root.is_dir():
        raise ConfigError(f'{root}: expected a directory of service templates')
    templates = {}
    for tree in sorted(root.iterdir()):
        if tree.name.startswith('.') or not tree.is_dir():
            continue
        path = tree / 'template.json'
        if tree.is_symlink() or path.is_symlink() or not path.is_file():
            raise ConfigError(f'{tree}: expected a template directory with template.json')
        definition = read_json(path)
        if not isinstance(definition, dict) or not NAME.fullmatch(tree.name) or definition.get('name') != tree.name:
            raise ConfigError(f'{path}: name must match the directory name')
        templates[tree.name] = definition
    if not templates:
        raise ConfigError(f'{root}: no service templates found')
    return templates


def load_descriptor(catalog, name):
    """The operations a runtime offers, or None when it declares none."""
    if not (catalog / name / 'runtime.json').is_file():
        raise ConfigError(f'unknown runtime {name}')
    # The manifest says where the descriptor is installed; its folder isn't always the runtime's name.
    sources = [entry['source'] for entry in read_json(catalog / name / 'runtime.json')['files'] or []
               if re.fullmatch(r'/usr/local/share/angelbase/[^/]+/descriptor\.json', entry['path'])]
    if len(sources) > 1:
        raise ConfigError(f'{name} installs more than one descriptor')
    return read_json(catalog / name / sources[0]) if sources else None


def check_operation(descriptor, key, values, bound=()):
    operation = descriptor['operations'].get(key)
    if not operation or operation.get('type') == 'message':
        raise ConfigError(f'{key} is not an operation')
    fields = operation['fields']
    for name in values:
        if name not in fields or name in bound:
            raise ConfigError(f'{key} does not take {name}')
    for name, field in fields.items():
        if field.get('required') and 'default' not in field and name not in values and name not in bound:
            raise ConfigError(f'{key} needs {name}')


def check_template(definition, catalog):
    """Refuse a template that calls something its runtimes no longer offer.

    The backend checks the definition itself when it is saved.
    """
    services = definition['services']
    descriptors = {key: load_descriptor(catalog, service['runtime']) for key, service in services.items()}
    for step in definition['steps']:
        if 'run' not in step:
            continue
        descriptor = descriptors[step['on']]
        if descriptor is None:
            raise ConfigError(f'{services[step["on"]]["runtime"]} has no operations')
        check_operation(descriptor, step['run'], step['values'])
        if 'table' not in step:
            continue
        table = descriptor.get('tables', {}).get(step['table'])
        if not table or step['run'] not in table.get('actions', {}):
            raise ConfigError(f'{step["run"]} is not an action of table {step["table"]}')
        recovery = step.get('if_exists')
        if not recovery:
            continue
        action = table.get('row_actions', {}).get(recovery['run'])
        if not action:
            raise ConfigError(f'{recovery["run"]} is not a row action of table {step["table"]}')
        check_operation(descriptor, recovery['run'], recovery['values'], action.get('bind', {}))
        for column in recovery['match']:
            if column not in table['columns']:
                raise ConfigError(f'table {step["table"]} has no column {column}')


def validate(root, catalog):
    templates = load_templates(root)
    for name, definition in templates.items():
        try:
            check_template(definition, catalog)
        except ConfigError as error:
            raise ConfigError(f'{name}: {error}') from None
        except (KeyError, TypeError, AttributeError) as error:
            raise ConfigError(f'{name}: incomplete definition: {error!r}') from None
    return templates


def plan(api, templates):
    existing = index(api.records('service_templates'))
    changes = [(name, definition, existing.get(name)) for name, definition in templates.items()
               if name not in existing or existing[name]['definition'] != definition]
    return changes, sorted(name for name in existing if name not in templates)


def apply(api, changes):
    for name, definition, old in changes:
        if old:
            api.request('PATCH', f'{COLLECTION}/{old["id"]}', {'definition': definition})
        else:
            api.request('POST', COLLECTION, {'name': name, 'definition': definition})
        print(f'Applied {name}' + ('' if old else '; it is off until an operator enables it'), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['validate', 'plan', 'apply'])
    parser.add_argument('directory', nargs='?', type=Path, default=ROOT / 'templates',
                        help='directory of service templates (default: %(default)s)')
    parser.add_argument('--catalog', type=Path, default=ROOT / 'catalog', help='runtimes to check against (default: %(default)s)')
    add_credential_arguments(parser)
    parser.add_argument('--write', action='store_true', help='required to apply changes')
    args = parser.parse_args()
    try:
        templates = validate(args.directory, args.catalog)
        if args.command == 'validate':
            print(f'Validated {len(templates)} service template(s)')
            return 0
        api = API(args.url, args.email, args.password_file)
        changes, unknown = plan(api, templates)
        for name, _, old in changes:
            print(f'{"UPDATE" if old else "CREATE"} {name}')
        for name in unknown:
            print(f'KEEP {name}: not in {args.directory}; disable or delete it in the backend')
        print(f'{len(changes)} change(s)')
        if args.command == 'apply':
            if not args.write:
                raise ConfigError('apply requires --write; no changes made')
            apply(api, changes)
        return 0
    except (ConfigError, OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
