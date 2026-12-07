# base-15-1-r9

FreeBSD 15.1 base renamed from `base-15-1-r8`: every shared path, executable and RPC
module now uses `angelbase`. Behavior is otherwise unchanged.

`angelbase-shell` starts a login shell with no arguments (the console Shell,
`abcli service shell`) and passes arguments to a plain `/bin/sh`
(`angelbase-shell -c <command>`, used by `abcli service exec`), so a profile greeting
never lands in a command's output. `process.run` ignores SIGPIPE while it writes stdin,
so a child that exits early (for example `lockf -t 0`) returns a failure instead of
killing the RPC process.

This is the only base in the catalog. `base-15-1-r7` and `base-15-1-r8` were removed
along with the rename.

Base runtime records cannot declare smoke tests. WordPress carries the SDK
compatibility checks in its child smoke tests; the shared SDK also has local
contract tests.
