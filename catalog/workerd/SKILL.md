---
name: use-runtime-workerd
description: Cloudflare Workers compatible (wrangler).
---

# workerd

Runs Cloudflare Workers projects with workerd, Cloudflare's open-source Workers runtime. Pick it for a project with a `wrangler.json` or `wrangler.jsonc`, such as one made with `npm create cloudflare`, including TypeScript.

## Prepare the project

- Put `wrangler.json` or `wrangler.jsonc` at the root of the project. `wrangler.toml` isn't supported: convert it to `wrangler.jsonc`.
- Set `compatibility_date` to 2026-12-02 or earlier, and never later than today.
- Commit `package-lock.json`. The service redeploys on its own when the runtime is upgraded (Stay Current is on by default), so builds must be reproducible. There is no C compiler, so npm packages with native addons don't build.
- These config fields work: `name`, `main`, `compatibility_date`, `compatibility_flags`, `vars`, `durable_objects`, `exports`, `migrations`, `kv_namespaces`, `r2_buckets`, `triggers`, `queues`, `workflows`, `d1_databases`, `secrets_store_secrets`, `ratelimits`, `no_bundle`, and `assets`. Other fields, such as `env` sections, `services`, `ai`, `routes`, `account_id`, and `observability`, are ignored with a warning.
- KV, D1, R2, Durable Objects, Queues, Workflows, cron triggers, rate limits, and Secrets Store run inside the service, not against Cloudflare's services. Their data starts empty.
- Not available: Workers AI, Vectorize, Hyperdrive, Browser Rendering, Email Workers, Containers, and other Cloudflare products. Python Workers are refused.
- Service variables aren't bindings: `env.FOO` only sees `vars` from the config. For secrets, see Everyday tasks.
- `request.url` keeps the client's `https://` scheme. The client's IP is in the `CF-Connecting-IP` header.
- Don't run `wrangler deploy` or `wrangler dev`; the platform builds and runs the project.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "workerd"]
```

From a repository, pass the build yourself; the start command is filled in. If the project builds assets, use `--build "npm install && npm run build"`.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "workerd", "--tier", "<tier>", "--repo", "<url>", "--build", "npm install"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

For a single Worker script in the Code editor, use `index.js` (or `.mjs`, `.ts`, `.mts`). It needs no config, but it can't import npm packages or declare bindings; use a repository for those. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "workerd", "--tier", "<tier>", "--source-filename", "index.js", "--source-code", "<code>"]
```

## Everyday tasks

- Keep KV, D1, R2, Durable Objects, Queues, and Workflows data across restarts and deploys with a volume. Its path, `.wrangler`, is filled in. Without a volume, the data is lost whenever the service restarts, sleeps, or is replaced.

```json
["--namespace", "<slug>", "volume", "create", "web-state", "--service", "web", "--size", "1024"]
```

- Add a secret: declare it in `secrets_store_secrets` with a `secret_name`, then set the variable `WORKERD_SECRET_<NAME>`, with the name uppercased and dashes changed to underscores. For `secret_name` `api-key`:

```json
["--namespace", "<slug>", "env", "set", "web", "WORKERD_SECRET_API_KEY=...", "--secret", "WORKERD_SECRET_API_KEY"]
```

  The Worker reads it with `await env.<binding>.get()`.
- Read `console.log` output and errors with `service logs web`, and build output with `release log web`.

## Troubleshooting

- Start fails on `compatibility_date`: it is later than 2026-12-02 or later than today. Lower it and redeploy.
- Start fails with `wrangler.toml is not supported`: convert the config to `wrangler.jsonc`.
- A warning that fields are ignored: expected for deploy-only fields. Remove them if they matter, such as `env` sections; use top-level settings instead.
- npm warns that `workerd` and `esbuild` install scripts were blocked: expected; the build still works.
- Stored data disappears after a deploy or sleep: the service has no volume. Add one.
- A binding is undefined: it uses an unsupported product or sits in an ignored field such as an `env` section or `services`.
- `env.MY_SECRET` is undefined after `env set`: service variables aren't bindings. Use `vars` for plain values and Secrets Store for secrets.
