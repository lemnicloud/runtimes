# base-15-1-r4

FreeBSD 15.1 base copied from r3, adding the shared Lua table-read, contextual
invocation and bounded process capture support. PostgreSQL uses this base for
read-only user tables and table-only operations. Commands still run as UID 1000.
Existing r3 runtimes and snapshots are retained. Build r4 ready before applying
PostgreSQL. Base smoke tests remain empty; child smoke tests exercise the SDK.
