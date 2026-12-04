'use strict';
// Preloaded into Node by /usr/local/workerd/bin/node (NODE_OPTIONS=--require=...).
//
// The npm `workerd` package (a dependency of miniflare and wrangler) ships no FreeBSD binary: its
// postinstall script and its main module both throw "Unsupported platform", so `npm install`
// fails. These hooks replace three files of that package, wherever it is installed, and nothing
// else:
//
//   install.js   no-op, so the install succeeds
//   lib/main.js  exports /usr/local/bin/workerd and its version and compatibility date
//   bin/workerd  runs /usr/local/bin/workerd
const { registerHooks } = require('node:module');
const { readFileSync } = require('node:fs');
const { fileURLToPath } = require('node:url');

const BIN = '/usr/local/bin/workerd';
const INFO = '/usr/local/libexec/angelcloud-workerd/workerd.json';
const FILE = /[\\/]node_modules[\\/]workerd[\\/](install\.js|lib[\\/]main\.js|bin[\\/]workerd)$/;

function info() {
  try {
    return JSON.parse(readFileSync(INFO, 'utf8'));
  } catch {
    return {};
  }
}

const SOURCES = {
  'install.js': () => '',
  'lib/main.js': () => {
    const { version, compatibilityDate } = info();
    return [
      'Object.defineProperty(exports, "__esModule", { value: true });',
      `exports.default = ${JSON.stringify(BIN)};`,
      `exports.compatibilityDate = ${JSON.stringify(compatibilityDate)};`,
      `exports.version = ${JSON.stringify(version)};`,
    ].join('\n');
  },
  'bin/workerd': () => [
    'const { spawnSync } = require("node:child_process");',
    `const r = spawnSync(${JSON.stringify(BIN)}, process.argv.slice(2), { stdio: "inherit" });`,
    'if (r.error) throw r.error;',
    'if (r.signal) process.kill(process.pid, r.signal);',
    'process.exit(r.status ?? 1);',
  ].join('\n'),
};

if (typeof registerHooks === 'function') {
  registerHooks({
    load(url, context, nextLoad) {
      if (url.startsWith('file:')) {
        const match = FILE.exec(fileURLToPath(url));
        if (match) {
          const source = SOURCES[match[1].replace(/\\/g, '/')]();
          return { format: 'commonjs', source, shortCircuit: true };
        }
      }
      return nextLoad(url, context);
    },
  });
}
