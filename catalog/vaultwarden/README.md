# vaultwarden

`setup/000.sh` downloads the pinned FreeBSD amd64 build from the companion [`vaultwarden-freebsd-build`](https://github.com/lemnicloud/vaultwarden-freebsd-build) repository, verifies the manifest's SHA-256 digest, installs `/usr/local/bin/vaultwarden`, and copies `web-vault` to `/usr/local/share/web-vault`.

`angelbase-vaultwarden` sets `ROCKET_ADDRESS` to `0.0.0.0` and `ROCKET_PORT` from `PORT`. When `PORT` is unset, the port is 8080.

## Environment

| Variable | Value |
|---|---|
| `DATA_FOLDER` | `/srv/data` |
| `IP_HEADER` | `X-Real-IP` |
| `WEB_VAULT_FOLDER` | `/usr/local/share/web-vault` |
