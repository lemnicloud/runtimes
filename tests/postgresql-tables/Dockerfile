FROM postgres:18
RUN apt-get update -qq && apt-get install -y --no-install-recommends lua5.4 lua-posix && rm -rf /var/lib/apt/lists/*
RUN useradd -u 1000 -m angelcloud
