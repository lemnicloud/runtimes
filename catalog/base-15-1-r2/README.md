# base-15-1-r2

FreeBSD 15.1 base, copied from r1, adding Lua 5.4, lua54-posix and the shared
`angelcloud.rpc` / `angelcloud.process` libraries under
`/usr/local/share/angelcloud/lua`. dkjson 2.11 is vendored with its license.
RPC executable paths are declared by child runtimes in `runtime.rpc`.
All RPC commands require UID 1000. Application scripts are interpreted Lua;
backend and runner enforce authorization, cell/version selection and timeouts.

Existing r1 deployments are unchanged. Only PocketBase is repointed to r2 here;
other runtimes can move when they add management operations.

Base runtime validation requires `smoke_tests` to be empty. The Lua module-loading
check lives on the PocketBase child runtime instead, where smoke tests are allowed.

The Lua validator accepts `password_random` as a password string. Browser generation
uses the field's `password_charset`; manually supplied passwords are not restricted
to that alphabet. Both password types receive the same read/default protections
in the backend and runner.
