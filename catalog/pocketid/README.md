# pocket-id

`setup/000.sh` downloads `pocket-id_freebsd_amd64` from the pinned GitHub release, verifies the manifest's SHA-256 digest, and installs `/usr/local/bin/pocket-id`.

`angelbase-pocket-id` execs that binary.

## Environment

| Variable | Value |
|---|---|
| `TRUST_PROXY` | `true` |
| `UPLOAD_PATH` | `/srv/data/uploads` |

## Actions and first-install setup

The runtime RPC descriptor provides a visible `setup.open` message operation,
with `post_install: true`, linking to `/setup`. It appears in Actions afterward
as well. There is no form, password input or invoke handler: create the first
administrator in Pocket ID itself. The adapter uses a bounded local HTTP probe
(`/usr/bin/fetch`, two-second timeout) to expose setup availability.

The console constructs the full HTTPS link from the service's public hostname.
Opening it launches a new tab and keeps the current setup step. Continue marks
the instructions acknowledged; it is not proof of application configuration.
Messages and link clicks are not RPC runs and create no activity request.

Deploy the updated message-capable backend, runner and frontend, then apply/build
this runtime and redeploy the service. The shared r9 SDK already supports the
adapter; no base change is required. `tests/test_pocketid_rpc.py` covers discovery,
HTTP readiness and rejection of direct read/invoke requests.
