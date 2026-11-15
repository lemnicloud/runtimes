# pocket-id

`setup/000.sh` downloads `pocket-id_freebsd_amd64` from the latest GitHub release, checks it against `checksums.txt`, and installs `/usr/local/bin/pocket-id`.

`angelcloud-pocket-id` execs that binary.

## Environment

| Variable | Value |
|---|---|
| `TRUST_PROXY` | `true` |
| `UPLOAD_PATH` | `/srv/data/uploads` |
