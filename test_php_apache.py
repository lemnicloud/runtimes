"""Exercise the launcher through its PHP-FPM process boundary."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).parent / 'catalog/php-8-apache/rootfs/usr/local/bin/angelcloud-php-apache'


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
            result = subprocess.run(['/bin/sh', str(LAUNCHER), str(root)], env=env,
                                    capture_output=True, text=True, timeout=10)
            return result, args.read_text().splitlines() if args.exists() else []

    def test_enabled_with_120_seconds_by_default(self):
        result, args = self.launch({})
        self.assertIn('opcache.enable=1', args)
        self.assertIn('opcache.validate_timestamps=1', args)
        self.assertIn('opcache.revalidate_freq=120', args)
        # The stub intentionally stops before serving requests.
        self.assertIn('PHP-FPM stopped', result.stderr)

    def test_environment_overrides_and_zero_interval(self):
        _, args = self.launch({'PHP_OPCACHE_ENABLE': '0',
                               'PHP_OPCACHE_VALIDATE_TIMESTAMPS': '0',
                               'PHP_OPCACHE_REVALIDATE_FREQ': '0'})
        self.assertIn('opcache.enable=0', args)
        self.assertIn('opcache.validate_timestamps=0', args)
        self.assertIn('opcache.revalidate_freq=0', args)
        _, args = self.launch({'PHP_OPCACHE_REVALIDATE_FREQ': '45'})
        self.assertIn('opcache.revalidate_freq=45', args)

    def test_bad_settings_fail_before_fpm_starts(self):
        for key, value in [('PHP_OPCACHE_ENABLE', 'yes'),
                           ('PHP_OPCACHE_VALIDATE_TIMESTAMPS', '2'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '-1'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '1.5'),
                           ('PHP_OPCACHE_REVALIDATE_FREQ', '120\nopcache.enable=0')]:
            with self.subTest(key=key, value=value):
                result, args = self.launch({key: value})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
                self.assertEqual(args, [])


if __name__ == '__main__':
    unittest.main()
