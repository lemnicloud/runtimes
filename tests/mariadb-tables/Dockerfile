FROM mariadb:11.8
RUN apt-get update -qq && apt-get install -y --no-install-recommends lua5.4 lua-posix openssl && rm -rf /var/lib/apt/lists/*
RUN getent passwd 1000 >/dev/null || useradd -u 1000 -m angelcloud
