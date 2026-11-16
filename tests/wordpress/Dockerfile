FROM php:8.5-fpm-trixie
RUN apt-get update -qq && apt-get install -y --no-install-recommends apache2 lua5.4 lua-posix curl ca-certificates openssl socat libpng-dev libzip-dev && docker-php-ext-install mysqli gd zip exif && rm -rf /var/lib/apt/lists/*
RUN getent passwd 1000 >/dev/null || useradd -u 1000 -m wordpress
