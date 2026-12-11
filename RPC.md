# RPC authoring and jail constraints

Use this guide with [CLAUDE.md](CLAUDE.md) when changing a runtime adapter. It
covers the adapter side of the service operations contract. The other sides are
implemented in [backend](https://github.com/lemnicloud/backend) (API, validation
and activity), [runner](https://github.com/lemnicloud/runner) (execution in the
jail) and [frontend](https://github.com/lemnicloud/frontend) (the Actions UI).
PostgreSQL is the reference
for tables; MariaDB also provides user/database tables, and PocketBase shows a
standalone setup action.

## Files and execution

Child runtimes use `base-15-1-r9`, which includes service-field validation. Set `runtime.rpc` to
`/usr/local/libexec/angelbase-svc-rpc` and install that Lua script with mode `0755`.
Its first lines are:

```lua
#!/usr/local/bin/lua54
package.path = '/usr/local/share/angelbase/lua/?.lua;' .. package.path
local rpc = require('angelbase.rpc')
local process = require('angelbase.process')
```

Register every installed file in `runtime.json.files`: executable, JSON descriptor
and any adapter helper modules. A file present in rootfs without a manifest entry
is not installed. Descriptors/helpers normally use mode `0644` and an
application-specific directory under `/usr/local/share/angelbase/`.

All RPC verbs execute as UID 1000 inside the jail, never as host root. The SDK
checks the effective UID too. Resolve account identity from the jail; a database
package's account name does not imply that the application runs as that account.
Do not require interactive login, a terminal, sudo or service-manager privileges.

The shared SDK entrypoint is `rpc.main(options)`:

| Option | Adapter responsibility |
| --- | --- |
| `descriptor` | Absolute JSON descriptor path |
| `inspect()` | Protocol/status plus keyed operation and table availability |
| `read[operation]()` | Optional non-secret prefill for an operation with `read: true` |
| `tables[table](query)` | Read-only page or direct row lookup |
| `invoke[operation](values, request_id, context)` | Mutation handler; values include freshly resolved bindings |

Only `invoke` mutates application state. Discovery, inspection and both read
forms must be safe to repeat. Use `process.run(argv, stdin)` to suppress arbitrary
child output, or `process.capture(argv, stdin, max_bytes)` for bounded output.
Capture returns output on success and nil on failure; the cap is at most 256 KiB.
It is not an error-log transport. Validate captured data before returning it.
Both helpers use literal argv and pipes; absolute executable paths are required.
Runner timeouts bound API execution; direct CLI callers do not get that runner
supervision automatically.

## Descriptor and forms

Use protocol 1 and keyed JSON objects: `operations`, `fields`, `tables`, columns,
select options and action references. IDs are keys containing definitions.
Ordering uses `operation_order`, `field_order`, `table_order` and `column_order`;
otherwise the UI sorts keys. Do not add an `id` property to operation definitions.

Visible form operations appear as standalone forms in Actions. `post_install: true`
adds a visible operation to the full-page setup sequence as well; it remains in
Actions afterward. There is no `available_in` split. Make setup operations safely
reusable: an administrator password action should rotate the password after setup,
not reinitialize existing data.

`hidden: true` hides standalone forms and requires a valid declared table context.
Hidden operations must be referenced by a table and cannot declare `post_install`
or operation-prefill `read` in this version. This is the current name of the flag;
do not author `table_only`. `destructive: true` selects destructive confirmation
styling; the runtime must still enforce its own protection rules.

The twelve input types are `text`, `textarea`, `password`, `password_random`,
`email`, `url`, `integer`, `number`, `boolean`, `select`, `multiselect`, `service`.
Use `default` for an actual non-secret default and `placeholder` for a hint.
The frontend applies defaults to omitted/empty-string submissions, preserving
explicit false, zero and null. Direct CLI handlers must implement any fallback
they need; the SDK does not synthesize form defaults for them.

`password_random` is editable and offers Generate, Show/Hide and Copy. Declare
`password_charset` and optionally `random_length` within the length bounds.
Generation happens in the browser using cryptographic randomness; the alphabet
does not restrict manually typed passwords. Neither password type may have a
default or be returned by prefill/table reads. Prefill may report secret presence
through `fields.<field>.is_set` without returning a secret value.

Form reads return a partial `values` object. Omit fields without saved values,
including required fields; do not return empty strings or null for required
inputs. Each returned value must satisfy its field schema. A fresh unconfigured
form should return `{"protocol":1,"values":{}}`, with an object rather than an
empty array. Submission still requires all required fields.

Use `"default": "{url}"` to prefill a field with the service's full public HTTPS
origin, without a trailing slash. `{url}` is expanded by the frontend in `text`,
`textarea` and `url` defaults and read values; suffixes such as `{url}/setup` work.
Saved values returned by `read` override defaults. User edits stay literal, and
passwords, service selectors and table-bound values are not interpolated. If the
public address is unavailable, the field stays blank for manual entry. This is
fixed token replacement, not a script or expression language. CLI callers must
supply a real URL; invocation validation does not accept an unresolved URL token.

URL templates require an updated backend, rebuilt/restarted runner and updated
frontend. They do not change the base SDK or require a new base revision.

Environment variables configure the running process. Account creation, password
changes and installation are RPC operations, not required credential variables.
The first-install action can be available while the cell is still starting and
before its TCP port opens. In `inspect`, distinguish RPC/setup availability from
listener health and table availability so setup is not blocked by its own wait loop.

## Service selectors and no-field actions

A `service` field is a dynamic selector with optional `runtime` filtering by
runtime name. Its value remains a private endpoint string, for example
`mariadb.default.internal:3306`, on the frontend, API and Lua handler. Declare it
with `{ "type": "service", "label": "Database", "runtime": "mariadb", "required": true }`.
Omit runtime to list all eligible listeners. Static options and nonempty defaults
are invalid; read/prefill can return a current endpoint. Use no object-valued
service reference, platform credentials or child RPC calls.

The choices endpoint is GET /api/namespaces/{id}/service-options, with network,
optional runtime/search/exclude/selected and page query parameters. Each page has
up to 50 items plus has_more; selected is independently resolved so a prefilled
choice remains visible outside the search/page. The API returns only safe choice
metadata. Both discovery and eligibility checks are read-only activity exclusions.

The backend checks namespace writer access, network ownership, the same private
network, runtime restriction and current primary listener endpoint. Workers and
the source service are excluded; stopped listeners remain selectable. Recheck
before invoke and near dispatch. Old request-key retries return their original
run. Missing/deleted/renamed/port-changed selections require reselection; no
persistent binding or automatic configuration rewrite is created. The Lua SDK
validates scalar shape; direct shell calls do not have platform inventory checks.

Required environment metadata can also declare type service and runtime. The
same control stores the chosen endpoint as ordinary run-stage configuration;
username/database/password are supplied separately. Typed service values must
be plain/non-secret. Validate environment saves, branches and deploys on the
backend, allowing network edits before reselection. Existing required metadata
without type retains its current behavior.

Service fields need the updated backend, **rebuilt and restarted runner** with
CAPABILITY_SERVICE_RPC_SERVICES, frontend and the r9 SDK.

An operation can have `fields: {}` and only a submit_label. It renders a normal
operation card with its submit button; there is no button field type. WordPress
uses this for the manual database.upgrade action, outside post-install.

## Message operations and application setup links

An operation with `type: "message"` renders an instruction card, not a form.
Omitted `type` retains existing form behavior; `type: "form"` is also accepted.
Messages stay visible in Actions, and `post_install: true` includes them in the
same full-page setup timeline. Pocket ID uses this to send users to its own setup:

```json
{
  "protocol": 1,
  "operations": {
    "setup.open": {
      "type": "message",
      "title": "Finish setting up Pocket ID",
      "description": "Open Pocket ID to create your first administrator account.",
      "post_install": true,
      "link": {"label": "Open Pocket ID setup", "path": "/setup"}
    }
  }
}
```

A message requires a link with a label and service-relative path. It cannot have
fields, field order, submit label, prefill read, hidden visibility or destructive
execution settings, and cannot be referenced by table actions. The backend
canonicalizes absent fields to an empty map for stable descriptor transport/hash.
Do not add an invoke handler: messages are not executable through the API or CLI.

The frontend resolves the public hostname with the same `serviceHost()` helper
used by the service page, combines it with the path and displays the full HTTPS
URL. Absolute/protocol-relative links, backslashes, control characters and escaped
versions of those unsafe forms are rejected. Links remain on the service origin;
there is no hostname template, runtime-provided origin or environment substitution.
If no public web address is available, show an explanation and disable the link.
Operation availability also gates opening it. Links open in a new tab without
sharing window.opener.

Opening the link does not advance post-install or claim setup succeeded. Continue
records a local acknowledgement and advances; Skip for now remains available.
The summary distinguishes Acknowledged from successful RPC actions. Viewing the
message, opening the link and acknowledging it produce no operation run/activity
request. Normal discovery/inspection remain read-only. No remote setup-completion
check is inferred from an acknowledgement.

See the [Pocket ID descriptor](catalog/pocketid/rootfs/usr/local/share/angelbase/pocketid/descriptor.json)
and [adapter](catalog/pocketid/rootfs/usr/local/libexec/angelbase-svc-rpc).
The adapter checks local HTTP readiness before enabling the setup link and exposes
no read/invoke handler. This feature adds typed backend/runner metadata and a
frontend renderer; it needs no shared SDK change. Deploy those binaries before
applying/building Pocket ID and redeploying the service.

## Tables, reads and bindings

Tables are top-level, read-only views, not field types or editable grids. Column
types are text, boolean, integer and number. Return only declared scalar columns;
never credentials, password verifiers, nested objects or HTML. Put **Create user**
in table `actions`; put **Change password** and **Delete user** in `row_actions`.
Their referenced operations use `hidden: true` to avoid duplicate Actions forms.

Keep four CLI verbs: `describe`, `inspect`, `read`, `invoke`. Table reads and
operation prefill share `read`, with mutually exclusive targets. Examples:

```json
{"protocol":1,"table":"users","query":{"limit":50}}
```

```json
{"protocol":1,"table":"users","query":{"row_key":"123"}}
```

```json
{"protocol":1,"operation":"settings.read"}
```

The prefill example requires a visible `settings.read` operation declaring
`read: true`; the operation key alone does not imply prefill support.

A table page returns protocol 1, a rows array and optionally `next_cursor`.
Each row has an opaque `id`, deterministic `revision`, keyed scalar `values`, and
keyed action availability. Empty rows must serialize as `[]`, not `{}`; the SDK
sets the array metatable. Queries default to 50 rows, maximum 100. `row_key`
lookup excludes cursor/limit. Cursors are bounded pagination positions, not SQL
fragments or authorization. Inspection includes keyed `tables` availability as
well as `operations`; a table failing to load must not block standalone setup.

`bind` maps operation input names to column keys. The UI presents bound values as
fixed context. Invocation submits only editable values and a typed context:

```json
{"protocol":1,"operation":"password.change","context":{"table":"users","action":"password.change","row_key":"123","row_revision":"revision"},"values":{"password":"example-only-password"}}
```

Header action contexts contain `table` and `action` without a row key/revision.
Row actions require both. The backend, runner and SDK validate placement and
re-resolve the row before merging bindings. Reject submitted bound fields rather
than letting clients override target identity. The adapter must also recheck
identity/protection under the relevant application lock or transaction immediately
before mutation; a rename or same-name replacement must not retarget the action.
Use stable IDs such as PostgreSQL role OIDs, not display names, for row identity.

See the actual [PostgreSQL descriptor](catalog/postgresql/rootfs/usr/local/share/angelbase/postgresql/descriptor.json),
[adapter](catalog/postgresql/rootfs/usr/local/libexec/angelbase-svc-rpc) and
[user helper](catalog/postgresql/rootfs/usr/local/share/angelbase/postgresql/users.lua).
The PostgreSQL users table displays Username and Administrator only. Creating a user optionally
creates a matching database (boolean default true). Deleting its owner fails until
ownership is transferred or the database is explicitly deleted. The separate
Databases table lists Database name and Owner, with hidden `database.create` and
`database.delete` operations. Creation defaults to owner postgres; deletion requires
an explicit data-loss checkbox, protects system/templates and preserves the owner
role. Never silently drop a database as part of user deletion, cascade role
dependencies or terminate active sessions. Database deletion uses a guarded OID/
revision rename to a random reserved name before top-level DROP; restoration may
fail safely with `execution_unknown`. See the
[PostgreSQL runtime guide](catalog/postgresql/README.md#database-management).

MariaDB uses the same hidden table actions with a fixed wildcard host `%` (the
MariaDB equivalent of `*`); do not offer host customization. Users and databases
created through Actions receive native generation markers: privilege-free private
roles for accounts and comments for schemas. Unmarked legacy objects are read-only.
MariaDB has no transactional account/database DDL: the adapter uses an advisory
lock and rechecks markers, but independent superuser DDL must not race it. Preserve
partially created data and report an unknown outcome when cleanup is unsafe.
See the [MariaDB runtime guide](catalog/mariadb/README.md#users-and-databases) and
[management helper](catalog/mariadb/rootfs/usr/local/share/angelbase/mariadb/management.lua).

## Output, errors and activity

Describe/inspect/read return one JSON document. Invoke emits controlled JSONL
progress and exactly one final result or error. Use `rpc.progress(message)`,
`rpc.success(message)` and `rpc.failure(code, message, fields)`; handlers return
the final object. Emit no banners or raw child stdout/stderr on the RPC stream.
The SDK rejects malformed requests, duplicate JSON keys and unknown request keys.
The document bound is 256 KiB; table text cells are limited to 4096 bytes.

Use fixed, actionable errors for known conditions, such as active connections,
dependent objects, an owned database or a stale target. Do not collapse every
failure into an undiagnosable message. Do not return raw SQL/application errors.
If an external mutation may have completed before a connection/process failure,
return `execution_unknown` and preserve data for inspection rather than claiming
rollback. Initialization must stage and publish complete data atomically where
possible and leave existing data intact on failure.

API invokes automatically use durable runs and accepted namespace activity.
Scripts have no activity credentials and emit no second completion event. Reads
and row resolution are excluded from activity. Keep submitted/bound values,
passwords, verifiers and SQL out of progress, activity and retained diagnostics.
Direct Shell/CLI invocation does not pass through the backend's API activity path.

PocketBase's native `superuser create` CLI is the explicit credential-argv
exception: its CLI requires positional email/password. Pass literal argv, suppress
child output, never interpolate shell source and never claim those arguments are
invisible to privileged process inspection. Prefer stdin-capable APIs elsewhere.

## Minimal jail pitfalls

These constraints come from the runner and failures observed in real service jails:

- **Incomplete `/dev`:** a tested jail exposed only `null`, `random`, `urandom`,
  `zero`. Do not assume `/dev/stdin`, `/dev/stdout`, `/dev/stderr`, `/dev/fd/0`,
  `/dev/tty` or Linux `/dev/shm` exists. Inherited descriptors still work: use
  `IFS= read -r`, Lua `io.read`, shell pipes, and `>&2` for stderr. The absence of
  `/dev/stdin` is not evidence that stdin itself is unavailable.
- **Password path versus stream:** PostgreSQL `initdb --pwfile` needs a path.
  Use a private named FIFO under an application-owned `/tmp` directory. Start a
  writer in the background so opening the FIFO cannot deadlock the caller.
  Always kill/reap the writer and remove its directory on success, failure and
  signals. A consumer failing before opening the pipe must not leak a writer.
  See [the tested initializer](catalog/postgresql/rootfs/usr/local/libexec/angelbase-postgres-init).
- **No writable system tree:** `/srv` and the jail root are read-only. Put durable
  data on `/srv/<mount>`; attached volumes are `noexec,nosuid`, so install scripts
  in the runtime template rather than executing them from the volume. `/tmp` and
  `/var/tmp` are temporary per-cell scratch and must not hold the only data copy.
- **Private sockets and locks:** `/var/run` is runner-owned/root-owned. Create an
  application-owned directory under `/tmp` for sockets, PIDs and lock files, with
  restrictive permissions. Use absolute paths for tools such as `/usr/bin/lockf`.
  PostgreSQL uses `/tmp/postgres`; its shell sets PGHOST to that directory and
  management clients explicitly select the private socket and fixed administrator.
- **Peer identity and defaults:** local database authentication must match the
  actual UID 1000 jail account, not the package's username. Pin management client
  routing so inherited client environment variables cannot redirect credentials.
  Preserve existing database rules/data when adding local management access.
- **Shared memory:** do not assume Linux shared-memory mounts or unrestricted host
  facilities. The PostgreSQL entrypoint explicitly uses
  `dynamic_shared_memory_type=sysv`. Verify application-specific requirements in
  the actual FreeBSD jail rather than copying host defaults.
- **FreeBSD shell and PATH:** use `/bin/sh`, not Bash syntax or GNU-only options.
  `command -v lockf initdb pg_isready` failed in the service shell we tested; probe
  one command at a time. Smoke tests should use absolute executable paths.
- **No interactive terminal:** RPC is a noninteractive stdin/stdout protocol.
  Avoid TTY-only prompts, terminal password readers and assumptions about shell
  startup files. The runner supplies the service environment after dropping
  privileges; adapter helpers should explicitly select required paths/accounts.

Credential-free diagnostics in the service Shell:

```sh
id -u
ls -l /dev
for tool in lockf initdb pg_isready mkfifo; do
    command -v "$tool"
done
for device in /dev/stdin /dev/stdout /dev/stderr /dev/fd/0 /dev/tty; do
    if [ -e "$device" ]; then ls -l "$device"; else printf 'absent: %s\n' "$device"; fi
done
```

Do not ask users to paste passwords, environment dumps or database credential files.

## Validation and rollout

Run `python3 runtime.py validate catalog` and `python3 -m unittest discover -s tests -t . -v`.
Use [tests/test_lua_rpc_tables.py](tests/test_lua_rpc_tables.py) for direct hidden/context/JSON
checks and the adapter-specific tests for lifecycle behavior. Native tests that
need a host CLI or an opt-in container can skip; report those skips. Linux tests
are useful but do not prove FreeBSD jail device, peer-auth or filesystem behavior.
Include child smoke tests for required SDK functions and installed executables.

When the protocol changes, update backend models/protobuf, runner validation,
frontend rendering, SDK, adapters, docs and relevant tests together. A UI-only
change needs only the frontend; an adapter-only change needs a child template
rebuild and service redeployment. Shared SDK changes require a rebuilt base and
child templates. Deploy matching backend/runner/frontend support before publishing
new descriptors. Review `runtime.py plan`, apply the base and wait for it to be ready, then
apply/build the children. Stay Current can upgrade eligible services after child
builds become ready; updating files alone does not change an existing cell.

`runtime.py apply` retains remote records absent from the local catalog. Removing
an old base directory is not a request to delete deployed runtime records or
snapshots. Keep credentials out of the repository.
