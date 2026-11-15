# base-15-1-r5

Shared FreeBSD 15.1 base for every runtime in the catalog. Provides Lua 5.4,
POSIX bindings, the shared RPC SDK, contextual table actions and bounded process
capture. The operation visibility flag is `hidden`; RPC commands run as UID 1000.

Build r5 ready before applying/building child runtimes. It is the only local
base definition. Existing deployed base records/snapshots remain untouched.
Base smoke tests remain empty; child smoke tests exercise their required SDK.
