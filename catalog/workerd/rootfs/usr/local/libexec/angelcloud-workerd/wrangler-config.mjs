// Writes the part of the project's wrangler.json or wrangler.jsonc that workerd accepts to
// <out dir>/wrangler.json, for angelcloud-workerd.
//
//   node wrangler-config.mjs <out dir>
//
// workerd rejects any top-level field it doesn't know, and new projects carry deploy-only ones
// (observability, upload_source_maps, placement, routes, ...): those are dropped with a warning.
// `main` and `assets.directory` become absolute, since the copy lives in <out dir>.
//
// Python Workers (`main` ending in .py, or the python_workers compatibility flag) are refused: workerd
// would download Pyodide at start.
//
// A directory with no wrangler config and exactly one .js, .mjs, .ts or .mts file, as a code editor
// service has, gets a generated config: the service's name (ANGEL_SERVICE_NAME), that file as `main`
// and workerd's own compatibility date.
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

// The top-level fields of workerd's wrangler support (src/workerd/server/cli/wrangler.rs).
const ACCEPTED = new Set([
  '$schema', 'name', 'main', 'compatibility_date', 'compatibility_flags', 'vars',
  'durable_objects', 'exports', 'migrations', 'kv_namespaces', 'r2_buckets', 'triggers', 'queues',
  'workflows', 'd1_databases', 'secrets_store_secrets', 'ratelimits', 'no_bundle', 'assets',
]);

function fail(message) {
  process.stderr.write(`angelcloud-workerd: ${message}\n`);
  process.exit(1);
}

// JSON with comments and trailing commas, as wrangler.jsonc allows. Comments go first, so a comma
// followed by a comment and then `}` or `]` is still trailing.
function stripJsonc(text) {
  return removeTrailingCommas(removeComments(text));
}

// Copies a string literal starting at text[i] (a quote) to out; returns the index of its end quote.
function copyString(text, i, out) {
  let j = i + 1;
  while (j < text.length && text[j] !== '"') j += text[j] === '\\' ? 2 : 1;
  out.push(text.slice(i, j + 1));
  return j;
}

function removeComments(text) {
  const out = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      i = copyString(text, i, out);
    } else if (c === '/' && text[i + 1] === '/') {
      while (i < text.length && text[i] !== '\n') i++;
      out.push('\n');
    } else if (c === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2);
      i = end < 0 ? text.length : end + 1;
      out.push(' ');
    } else {
      out.push(c);
    }
  }
  return out.join('');
}

function removeTrailingCommas(text) {
  const out = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      i = copyString(text, i, out);
    } else if (c === ',') {
      let j = i + 1;
      while (j < text.length && /\s/.test(text[j])) j++;
      if (text[j] !== '}' && text[j] !== ']') out.push(c);
    } else {
      out.push(c);
    }
  }
  return out.join('');
}

const out = process.argv[2];
if (!out) fail('usage: wrangler-config.mjs <out dir>');

const WORKERD_INFO = '/usr/local/libexec/angelcloud-workerd/workerd.json';
const SCRIPT = /\.(js|mjs|ts|mts)$/;

// The config for a directory holding a single Worker script, or null.
function singleScriptConfig() {
  const scripts = readdirSync('.', { withFileTypes: true })
    .filter((entry) => entry.isFile() && SCRIPT.test(entry.name))
    .map((entry) => entry.name);
  if (scripts.length !== 1) return null;
  const { compatibilityDate } = JSON.parse(readFileSync(WORKERD_INFO, 'utf8'));
  process.stderr.write(`angelcloud-workerd: no wrangler config, serving ${scripts[0]} (compatibility_date ${compatibilityDate})\n`);
  const service = process.env.ANGEL_SERVICE_NAME ?? '';
  const name = /^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(service) ? service : 'worker';
  return { name, main: scripts[0], compatibility_date: compatibilityDate };
}

const name = ['wrangler.json', 'wrangler.jsonc'].find((file) => existsSync(file));
let config;
if (name) {
  try {
    config = JSON.parse(stripJsonc(readFileSync(name, 'utf8')));
  } catch (e) {
    fail(`cannot read ${name}: ${e.message}`);
  }
} else if (existsSync('wrangler.toml')) {
  fail('wrangler.toml is not supported. Convert it to wrangler.jsonc.');
} else {
  config = singleScriptConfig();
  if (!config) {
    fail(`no wrangler.json or wrangler.jsonc in ${process.cwd()}, and not exactly one .js, .mjs, .ts or .mts file to serve without one`);
  }
}
if (!config || typeof config !== 'object' || Array.isArray(config)) fail(`${name} is not a JSON object`);

const flags = Array.isArray(config.compatibility_flags) ? config.compatibility_flags : [];
if ((typeof config.main === 'string' && config.main.endsWith('.py')) || flags.includes('python_workers')) {
  fail('Python Workers are not supported on this runtime.');
}

const kept = {};
const dropped = [];
for (const [key, value] of Object.entries(config)) {
  if (ACCEPTED.has(key)) kept[key] = value;
  else dropped.push(key);
}
if (dropped.length) {
  process.stderr.write(`angelcloud-workerd: ${name}: ignoring ${dropped.join(', ')}\n`);
}

if (typeof kept.main === 'string') kept.main = resolve(kept.main);
if (kept.assets && typeof kept.assets.directory === 'string') {
  kept.assets = { ...kept.assets, directory: resolve(kept.assets.directory) };
}

writeFileSync(join(out, 'wrangler.json'), `${JSON.stringify(kept, null, 2)}\n`);
