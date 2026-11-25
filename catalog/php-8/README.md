# php-8

`angelcloud-php-lighttpd <docroot>` serves a PHP application with lighttpd and
PHP 8.5/FPM. The launcher resolves relative document roots from the service's
working directory and listens on `PORT` (1024–65535).

lighttpd serves static files and sends `.php` requests over a private FPM socket.
When the document root contains `index.php`, missing paths go to that front
controller with the original request URI and query string. Use a public-only
document root for applications that keep code and configuration outside it.
Choose the Apache runtime for applications that depend on `.htaccess`.

The [PHP-FPM and OPcache settings](../php-8-apache/README.md#environment) match
PHP (Apache). Both default to `ondemand`, five workers at most, and a 10-second
idle timeout. `ANGEL_PHP_WORKDIR` overrides `/tmp/.angelcloud-php-lighttpd`.
Configuration, the socket, and temporary files live there. PHP-FPM logs go to
service stdout, and lighttpd logs to service stderr.
