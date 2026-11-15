# base-15-1-r3

FreeBSD 15.1 base copied from the current r2 catalog, with Lua 5.4, lua54-posix
and the shared `angelcloud.rpc` / `angelcloud.process` libraries under
`/usr/local/share/angelcloud/lua`. dkjson 2.11 is vendored with its license.

This revision pins the Lua validator that accepts `password_random`, avoiding
older r2 snapshots that reject generated-password fields. Generation happens in
the frontend using `password_charset` and `random_length`; the Lua validator
applies ordinary password length bounds to submitted strings. All RPC commands
require UID 1000. Child runtimes declare their executable in `runtime.rpc`.

PocketBase now uses r3. Apply this base and wait until its template is ready
before applying PocketBase, then wait for the child build and redeploy the service.
Existing r1/r2 templates are unaffected. Other runtimes keep their current base.

Base runtime validation requires `smoke_tests` to be empty. The PocketBase child
smoke test checks the shared library's `password_random` support instead.
