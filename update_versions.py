#!/usr/bin/env python3
"""Resolve current primary component pins for the FreeBSD runtime catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

from runtime import ConfigError, SHA256, dump, read_json

RELEASES = {
    'bun': ('oven-sh/bun', 'bun-v', 'bun-freebsd-x64.zip'),
    'pocketbase': ('lemnicloud/pocketbase-freebsd-build', 'v', 'pocketbase-v{version}-freebsd-amd64.tar.zst'),
    'pocketid': ('pocket-id/pocket-id', 'v', 'pocket-id_freebsd_amd64'),
    'vaultwarden': ('lemnicloud/vaultwarden-freebsd-build', '', 'vaultwarden-v{version}-freebsd-amd64.tar.zst'),
    'workerd': ('lemnicloud/workerd-freebsd-build', 'v', 'workerd-v{version}-freebsd-amd64.tar.zst'),
}
PORTS = {
    'mariadb': 'mariadb118-server',
    'node-24': 'node24',
    'php-8': 'php85',
    'php-8-apache': 'php85',
    'postgresql': 'postgresql18-server',
    'python-3': 'python314',
}
# Versioned companion packages ship from the same port as the primary and must
# advance with it. Unversioned companions already follow the repo on their own.
COMPANIONS = {
    'postgresql': ('postgresql18-contrib',),
}
CATALOG = Path(__file__).resolve().parent / 'catalog'
ODOO_PIN = Path('odoo-20/rootfs/usr/local/share/angelbase/odoo/CORE_COMMIT_PIN')
DOTTED_VERSION = r'[0-9]+(?:\.[0-9]+){1,2}'
PKG_VERSION = rf'({DOTTED_VERSION})(?:_[0-9]+)?(?:,[0-9]+)?'


def fetch(url):
    return urlopen(Request(url, headers={'User-Agent': 'angelbase-runtime-updates'}), timeout=60)


def fetch_json(url):
    with fetch(url) as response:
        return json.load(response)


def release_version(source, tag, prefix=''):
    match = re.fullmatch(rf'{re.escape(prefix)}({DOTTED_VERSION})', tag)
    if not match:
        raise ConfigError(f'{source}: unexpected release version {tag!r}')
    return match[1]


def github_pin(repo, prefix, asset_pattern):
    release = fetch_json(f'https://api.github.com/repos/{repo}/releases/latest')
    tag = release['tag_name']
    version = release_version(repo, tag, prefix)
    asset_name = asset_pattern.format(version=version)
    for asset in release['assets']:
        if asset['name'] == asset_name and asset['state'] == 'uploaded':
            digest = (asset.get('digest') or '').removeprefix('sha256:')
            if re.fullmatch(SHA256, digest):
                return version, digest
    print(f'{repo} {tag}: waiting for {asset_name} and its SHA-256 digest')
    return None


def go_pin():
    for release in fetch_json('https://go.dev/dl/?mode=json'):
        if release['stable']:
            for asset in release['files']:
                if (asset['os'], asset['arch'], asset['kind']) == ('freebsd', 'amd64', 'archive'):
                    return release_version('Go', release['version'], 'go'), asset['sha256']
    raise ConfigError('Go: no stable FreeBSD amd64 archive found')


def wordpress_pin(current):
    offers = fetch_json('https://api.wordpress.org/core/version-check/1.7/?locale=en_US')['offers']
    version = next(offer['version'] for offer in offers if offer['response'] == 'upgrade')
    if not is_newer('wordpress', current, version):
        return None
    url = f'https://downloads.wordpress.org/release/wordpress-{version}.tar.gz'
    with fetch(url + '.sha1') as response:
        expected = response.read(128).decode('ascii').strip()
    archive_sha1, archive_sha256 = hashlib.sha1(), hashlib.sha256()
    with fetch(url) as response:
        while chunk := response.read(1024 * 1024):
            archive_sha1.update(chunk)
            archive_sha256.update(chunk)
    if archive_sha1.hexdigest() != expected:
        raise ConfigError(f'WordPress {version}: archive checksum mismatch')
    return version, archive_sha256.hexdigest()


def odoo_commit():
    commit = fetch_json('https://api.github.com/repos/odoo/odoo/commits/20.0')['sha']
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ConfigError(f'Odoo: unexpected commit {commit!r}')
    return commit


def update_odoo(catalog):
    path = catalog / ODOO_PIN
    current = path.read_text(encoding='utf-8').strip()
    commit = odoo_commit()
    if current == commit:
        print('odoo-20: source pin is current')
        return False
    path.write_text(commit + '\n', encoding='utf-8')
    print('odoo-20: updated source pin')
    return True


def is_newer(name, current, candidate):
    def parts(version):
        return tuple(map(int, release_version(name, version).split('.')))

    new = parts(candidate)
    if not current:
        return True
    return new > parts(current)


def package_requests(manifests):
    for name, package in PORTS.items():
        record = manifests[name]['runtime']
        parent = manifests.get(record['parent'], {}).get('runtime', {})
        if not parent.get('base') or parent['freebsd_release'] != '15.1':
            raise ConfigError(f'{name}: update the FreeBSD package lookup for this base release')
        current = package_entry(record, package)
        yield name, package, current.removeprefix(package + '-') if current != package else '-'


def package_entry(record, package):
    matches = [entry for entry in record['packages']
               if entry == package or re.fullmatch(rf'{re.escape(package)}-{PKG_VERSION}', entry)]
    if len(matches) != 1:
        raise ConfigError(f'{record["name"]}: expected exactly one {package} entry')
    return matches[0]


def set_package(record, package, version):
    match = re.fullmatch(PKG_VERSION, version)
    if not match:
        raise ConfigError(f'{record["name"]}: invalid package version {version!r}')
    current = package_entry(record, package)
    record['packages'] = [f'{package}-{version}' if entry == current else entry for entry in record['packages']]
    record['version'] = match[1]


def update(catalog, versions, binaries_only=False):
    manifests = {p.parent.name: read_json(p) for p in sorted(catalog.glob('*/runtime.json'))}
    before = {name: dump(m) for name, m in manifests.items()}
    for name in (*RELEASES, 'go', 'wordpress'):
        manifest = manifests[name]
        record = manifest['runtime']
        current = record.get('version', '')
        if name in RELEASES:
            pin = github_pin(*RELEASES[name])
        elif name == 'go':
            pin = go_pin()
        else:
            pin = wordpress_pin(current)
        if pin and is_newer(name, current, pin[0]):
            if not re.fullmatch(SHA256, pin[1]):
                raise ConfigError(f'{name}: invalid digest')
            record['version'], manifest['sha256'] = pin

    if not binaries_only:
        if set(versions) != set(PORTS):
            raise ConfigError('FreeBSD package results do not match the catalog')
        for name, package, _ in package_requests(manifests):
            record = manifests[name]['runtime']
            set_package(record, package, versions[name])
            for companion in COMPANIONS.get(name, ()):
                set_package(record, companion, versions[name])

    for name, manifest in manifests.items():
        if dump(manifest) != before[name]:
            (catalog / name / 'runtime.json').write_text(dump(manifest), encoding='utf-8')
            print(f'{name}: updated catalog pin')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--package-requests', action='store_true')
    source.add_argument('--package-results', type=Path)
    source.add_argument('--binaries-only', action='store_true')
    source.add_argument('--odoo', action='store_true', help='pin the current odoo/odoo 20.0 commit')
    args = parser.parse_args()
    if args.package_requests:
        manifests = {p.parent.name: read_json(p) for p in sorted(CATALOG.glob('*/runtime.json'))}
        for request in package_requests(manifests):
            print(*request)
        return
    if args.odoo:
        update_odoo(CATALOG)
        return
    versions = {}
    if args.package_results:
        for line in args.package_results.read_text().splitlines():
            name, version = line.split()
            if name in versions:
                raise ConfigError(f'{name}: duplicate package result')
            versions[name] = version
    update(CATALOG, versions, args.binaries_only)


if __name__ == '__main__':
    try:
        main()
    except (ConfigError, OSError, KeyError, ValueError, StopIteration) as error:
        print(f'error: {error}', file=sys.stderr)
        sys.exit(1)
