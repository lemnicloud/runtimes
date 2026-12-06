# base-15-1-r8

FreeBSD 15.1 base copied from r7, retaining its packages and RPC behavior. What changed from r7: `angelcloud-shell` starts a login shell with no arguments (the console Shell, `abcli service shell`) and passes arguments to a plain `/bin/sh` (`angelcloud-shell -c <command>`, used by `abcli service exec`), so a profile greeting never lands in a command's output.
`process.run` ignores SIGPIPE while it writes stdin, so a child that exits early
(for example `lockf -t 0`) returns a failure instead of killing the RPC process.

Build r7 ready before rebuilding its children. r6 has been removed from the local
catalog; deployed snapshots remain unchanged.

Base runtime records cannot declare smoke tests. WordPress carries the SDK
compatibility checks in its child smoke tests; the shared SDK also has local
contract tests.
