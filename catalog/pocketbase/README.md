# pocketbase

`setup/000.sh` downloads the pinned FreeBSD amd64 build from the companion [`pocketbase-freebsd-build`](https://github.com/lemnicloud/pocketbase-freebsd-build) repository, verifies the manifest's SHA-256 digest, and installs `/usr/local/bin/pocketbase`.

`angelbase-pocketbase` requires `PORT`. It creates `/srv/data/pb_data`, `/srv/data/pb_hooks`, and `/srv/data/pb_public`, then serves on `0.0.0.0:$PORT`.

Attach a volume at `/srv/data` when the data should outlive the cell. The script creates those directories either way.

## Actions operations

`runtime.rpc` points to `/usr/local/libexec/angelbase-svc-rpc`, an interpreted
Lua script using the shared modules from `base-15-1-r9`. `superuser.create` appears
in Actions and the post-install setup page. All RPC commands run as UID 1000.

The handler invokes the bundled PocketBase command directly:

```text
pocketbase --dir=/srv/data/pb_data ... superuser create -- <email> <password>
```

Existing email addresses are rejected; this operation does not reset passwords.
The custom JS upsert hook is removed. Management commands use isolated hook and
migration directories, so application hooks are not loaded for account creation.

The RPC receives credentials through stdin. PocketBase's native create command
requires positional arguments, so its child process temporarily has credentials
in argv; no shell interpolation is used. Child stdout/stderr are suppressed,
and credentials are not retained in platform execution or activity records.

The administrator password uses `password_random`. Its `password_charset` includes
lowercase/uppercase letters, digits and symbols. Generate offers a secure random
password; you can still type your own. Copy/save the password before creating the
account, because it is cleared after the action completes.

`random_length: 20` sets the exact generated length; manually typed passwords only
need to meet the ordinary min/max constraints. The adapter and build smoke test
probe for `password_random` support so a child cloned from an older SDK snapshot
fails with a compatibility diagnostic. Apply r9 and wait for its build, then
apply/rebuild PocketBase and redeploy the service; existing clones do not change
when their base definition is updated.
