# pocketbase

`setup/000.sh` downloads the latest FreeBSD amd64 build from `lemnicloud/pocketbase-freebsd-build`, checks the sha256, and installs `/usr/local/bin/pocketbase`.

`angelcloud-pocketbase` requires `PORT`. It creates `/srv/data/pb_data`, `/srv/data/pb_hooks`, and `/srv/data/pb_public`, then serves on `0.0.0.0:$PORT`.

Attach a volume at `/srv/data` when the data should outlive the cell. The script creates those directories either way.

## Manage operations

This runtime uses `base-15-1-r2` and declares its Lua executable in `runtime.rpc`.
`superuser.upsert` is available in Manage and in the post-install popup. It runs
as UID 1000, reads credentials on stdin, and uses a trusted PocketBase JS command
to create or update the superuser in the existing data directory. Neither the
password nor email is saved in platform execution/activity records. Creating or
updating an account does not imply that existing authenticated sessions are revoked.
