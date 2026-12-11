"""Exercise the launcher through its PHP-FPM process boundary."""
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parent.parent / 'catalog/php-8-apache/rootfs/usr/local/bin/angelbase-php-apache'
LIGHTTPD_LAUNCHER = Path(__file__).resolve().parent.parent / 'catalog/php-8/rootfs/usr/local/bin/angelbase-php-lighttpd'


class PHPApacheTest(unittest.TestCase):
    def launch(self, overrides):
        with tempfile.TemporaryDirectory(prefix='angel-php-') as temporary:
            root = Path(temporary)
            args = root / 'fpm-args'
            modules = root / 'modules'
            modules.mkdir()
            (modules / 'mod_mpm_event.so').touch()
            fpm = root / 'php-fpm'
            # Capture the actual arguments passed by the launcher, then exit
            # before creating a socket. No web server is needed for this test.
            fpm.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$TEST_FPM_ARGS"\nexit 0\n')
            fpm.chmod(0o755)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('PHP_', 'ANGEL_'))}
            env.update(PORT='8080', ANGEL_PHP_FPM=str(fpm), ANGEL_HTTPD='/usr/bin/true',
                       ANGEL_PHP_WORKDIR=str(root / 'work'), ANGEL_APACHE_MODDIR=str(modules),
                       TEST_FPM_ARGS=str(args))
            env.update(overrides)
            result = subprocess.run(['/bin/sh', str(self.launcher), str(root)], env=env,
                                    capture_output=True, text=True, timeout=10)
            config = root / 'work/php-fpm.conf'
            return result, args.read_text().splitlines() if args.exists() else [], (
                config.read_text().splitlines() if config.exists() else [])

    launcher = LAUNCHER

    def test_enabled_with_120_seconds_by_default(self):
        result, args, config = self.launch({})
        self.assertIn('opcache.enable=1', args)
        self.assertIn('opcache.validate_timestamps=1', args)
        self.assertIn('opcache.revalidate_freq=120', args)
        self.assertIn('pm = ondemand', config)
        self.assertIn('pm.process_idle_timeout = 10s', config)
        self.assertNotIn('pm.start_servers = 2', config)
        # The stub intentionally stops before serving requests.
        self.assertIn('PHP-FPM stopped', result.stderr)

    def test_environment_overrides_and_zero_interval(self):
        _, args, config = self.launch({'PHP_OPCACHE_ENABLE': '0',
                                       'PHP_OPCACHE_VALIDATE_TIMESTAMPS': '0',
                                       'PHP_OPCACHE_REVALIDATE_FREQ': '0',
                                       'PHP_FPM_PM_CONTROL': 'dynamic'})
        self.assertIn('opcache.enable=0', args)
        self.assertIn('opcache.validate_timestamps=0', args)
        self.assertIn('opcache.revalidate_freq=0', args)
        self.assertIn('pm = dynamic', config)
        self.assertIn('pm.start_servers = 2', config)
        self.assertNotIn('pm.process_idle_timeout = 10s', config)
        _, args, _ = self.launch({'PHP_OPCACHE_REVALIDATE_FREQ': '45'})
        self.assertIn('opcache.revalidate_freq=45', args)

    def test_bad_settings_fail_before_fpm_starts(self):
        for key, value in [('PHP_OPCACHE_ENABLE', 'yes'),
                           ('PHP_OPCACHE_VALIDATE_TIMESTAMPS', '2'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '-1'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '1.5'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '120\nopcache.enable=0')]:
            with self.subTest(key=key, value=value):
                result, args, _ = self.launch({key: value})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
                self.assertEqual(args, [])


class PHPLighttpdTest(PHPApacheTest):
    launcher = LIGHTTPD_LAUNCHER

    def launch(self, overrides):
        return super().launch({'ANGEL_LIGHTTPD': '/usr/bin/true', **overrides})


class ApacheAccessRuleTest(unittest.TestCase):
    """The generated deny rule mirrors lighttpd and keeps /.well-known/ open."""

    def test_dotfiles_and_source_variants_are_denied(self):
        with tempfile.TemporaryDirectory(prefix='angel-php-') as temporary:
            root = Path(temporary)
            modules = root / 'modules'
            modules.mkdir()
            for name in ('mpm_event', 'authz_core'):
                (modules / f'mod_{name}.so').touch()
            fpm = root / 'php-fpm'
            fpm.write_text('#!/bin/sh\nexit 0\n')
            fpm.chmod(0o755)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('PHP_', 'ANGEL_'))}
            env.update(PORT='8080', ANGEL_PHP_FPM=str(fpm), ANGEL_HTTPD='/usr/bin/true',
                       ANGEL_PHP_WORKDIR=str(root / 'work'), ANGEL_APACHE_MODDIR=str(modules))
            subprocess.run(['/bin/sh', str(LAUNCHER), str(root)], env=env,
                           capture_output=True, text=True, timeout=10)
            conf = (root / 'work/httpd.conf').read_text()
        match = re.search(r'<LocationMatch "([^"]+)">\s*Require all denied', conf)
        self.assertIsNotNone(match)
        rule = re.compile(match.group(1))
        for path in ('/.env', '/.htpasswd', '/.git/config', '/config.inc', '/A.INC',
                     '/x.phtml', '/x.php5', '/x.phps', '/x.phar', '/.well-known/.hidden'):
            with self.subTest(path=path):
                self.assertIsNotNone(rule.search(path))
        for path in ('/', '/index.php', '/x.php/extra', '/style.css', '/phpinfo.txt',
                     '/.well-known/acme-challenge/token', '/.well-known'):
            with self.subTest(path=path):
                self.assertIsNone(rule.search(path))


if __name__ == '__main__':
    unittest.main()
