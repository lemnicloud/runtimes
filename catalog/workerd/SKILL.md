---
name: use-runtime-workerd
description: Runtime guide for workerd services (Cloudflare Workers compatible): wrangler.json/wrangler.jsonc projects as created by create-cloudflare, npm install build, angelcloud-workerd start command, supported config fields and bindings, and the .wrangler volume for state. Load when creating, configuring, deploying, or debugging a service on the workerd runtime.
---

# workerd runtime

## What it is
- Code runtime (not an application) based on `base-15-1-r7`: Cloudflare's open-source Workers runtime, workerd 1.20261202.1, built for FreeBSD amd64. Runs as user `workerd`, shell `/usr/local/bin/angelcloud-shell`.
- Also installed: Node 24 with npm, and esbuild.
- Minimum 0.5 CPU and 512 MB memory. On-demand eligible (public web services only).
- A repository project needs `wrangler.json` or `wrangler.jsonc` next to its code. `wrangler.toml` is not supported; convert it to `wrangler.jsonc`.
- A code editor service is a single Worker script (`index.js`, or `.mjs`, `.ts`, `.mts`) without a config: the runtime generates one, named after the service, with that file as `main` and compatibility date 2026-12-02. It cannot import npm packages (there is no `npm install`) or declare bindings; use a repository for those.

## Build and start
| Setting | Repository service | Code editor service |
| --- | --- | --- |
| Source | your repo, with `wrangler.json` or `wrangler.jsonc` | `index.js` |
| Build script | `npm install` | empty |
| Start command (`entrypoint`) | `angelcloud-workerd` | `angelcloud-workerd` |

The editor starter:
```js
// A single-file Worker. For npm packages, bindings (KV, D1, R2, Durable
// Objects, Queues, ...), static assets and other Worker features, deploy
// your own Git repository with a wrangler.json or wrangler.jsonc instead.
export default {
  async fetch(request, env, ctx) {
    const { pathname } = new URL(request.url);

    if (pathname === "/") {
      return new Response("Hello from angelbase!");
    }

    return Response.json({ error: "Not Found" }, { status: 404 });
  },
};
```

A project from `npm create cloudflare` works as is, TypeScript included. `angelcloud-workerd` copies the fields workerd accepts from the wrangler config to `/tmp`, logs the ones it ignores (for example `observability`, `upload_source_maps`), and runs `workerd serve` on `*:$PORT`. workerd bundles `main` with esbuild at start, using the project's own esbuild (`node_modules/.bin/esbuild`, installed with `wrangler`) or else the system one.

## wrangler config
- Used: `name`, `main`, `compatibility_date`, `compatibility_flags`, `vars`, `durable_objects`, `exports`, `migrations`, `kv_namespaces`, `r2_buckets`, `triggers`, `queues`, `workflows`, `d1_databases`, `secrets_store_secrets`, `ratelimits`, `no_bundle`, `assets`.
- Every other top-level field is ignored with a warning, including `env` sections, `services`, `ai`, `routes` and `account_id`.
- KV, D1, R2, Queues, cron triggers, Workflows, Secrets Store, rate limits and Durable Objects run locally in workerd, not against Cloudflare's services.
- workerd always runs with `--experimental`, which most of these need.
- Python Workers (`main` ending in `.py`, or the `python_workers` flag) are refused at start.
- `compatibility_date` cannot be later than this workerd supports (2026-12-16) or later than today.

## State
- Durable Objects, KV, D1, R2, Queues, Workflows and caches are stored in `.wrangler/state/workerd` when a volume is mounted at `.wrangler` (mount path `.wrangler`). Without it they are kept in `/tmp` and lost when the cell stops or is replaced.
- A service with a volume runs one cell.

## Variables and secrets
- `vars` are literal values from the config file. Service environment variables are not bindings.
- Secrets Store secrets read `WORKERD_SECRET_<NAME>` (for `secret_name` `api-key`: `WORKERD_SECRET_API_KEY`); set those as secret service variables. `env.<binding>.get()` returns the value.

## npm and wrangler
- `npm install` works for projects that depend on `wrangler`, and `npx wrangler` runs: the runtime points the npm `workerd` package, which has no FreeBSD build, at its own workerd. npm warns that `workerd` and `esbuild` install scripts were blocked; that is expected.

## Pitfalls
- Default port when `PORT` is unset is 8787. Web services always get `PORT` from the platform.
- As on Cloudflare, `request.url` keeps the client's scheme (`https://` behind the platform's TLS), and `request.headers.get("CF-Connecting-IP")` is the client address, set by the platform's edge and never the client's own value. `X-Real-IP` and `X-Forwarded-For` carry the same address.
- `console.log` output and errors are in the service logs.

## Platform rules that apply to every code runtime

- Web service: set `type` to `web` and `port` (platform default for your own code is 3000). The platform exports `PORT` with that value. The process must listen on `0.0.0.0:$PORT`, never `127.0.0.1`. A `worker` has no port and no inbound traffic.
- `/srv` (the checked-out source plus build output) is read-only at run time. Install dependencies and generate assets in `build_script`, not at start. Persistent data goes on a volume mounted under `/srv/<mount path>` (create it with `volumes create`). `/tmp` and `/var/tmp` are scratch and vanish when the cell is replaced.
- A service with a volume runs exactly one cell and has a short interruption on each deploy. Without a volume, new cells start before old ones stop.
- `build_script` runs after checkout from the working directory (`root_dir`) with the service's environment. A failing command aborts the deploy and the previous release keeps running. Defaults: 5 minute limit and 1 GB disk outside `/srv` and the build cache. Never start daemons or watchers in the build; they are killed when it ends. `$ANGEL_BUILD_CACHE` is a directory that survives between builds for custom caches.
- `entrypoint` is the start command. It runs from the working directory and must stay in the foreground.
- Repository service: set `repo_url`, `ref`, optional `root_dir`, `build_script`, `entrypoint`. Private repositories use a Git secret (`git_secret`), never credentials in the URL. Code editor service: set `source_filename` (one filename, no directories) and `source_code` (single file, up to 512 KB). A service uses either a repository or the editor, never both.
- The runtime cannot be changed after creation. Environment variables: `services set-env` replaces the whole list, so send every variable to keep. Mark credentials `secret`, and use `"stage": "build"` for variables the build needs.
- Before creating, read `platform runtimes --runtime <slug> --format json` for the exact `example_*` fields and the smallest tier per model. Use the smallest tier unless the user asks otherwise. Then follow `service-create` and `service-deploy`.
- If `stay_current` is on, the service is rebuilt automatically when this runtime is upgraded, so builds must be reproducible.
