# base-15-1-r5

FreeBSD 15.1 base copied from r4, retaining the shared Lua table-read, contextual
invocation and bounded process capture support. PostgreSQL uses this base for
read-only user tables and hidden operations. Commands still run as UID 1000.
Uses `hidden` for operation visibility and context enforcement.
Existing r3/r4 runtimes and snapshots are retained. Build r5 ready before applying
PostgreSQL. Base smoke tests remain empty; child smoke tests exercise the SDK.
