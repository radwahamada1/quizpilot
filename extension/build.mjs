// node build.mjs            -> dist/       (load this one in Chrome)
// node build.mjs --test URL -> dist-test/  (automated tests: talks to a stub API at URL)
// node build.mjs --live     -> dist-live/  (manual runs against real Google on local test pages)
import { build } from 'esbuild';
import { cpSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';

const i = process.argv.indexOf('--test');
const api = i > 0 ? process.argv[i + 1] : null;
const narrow = process.argv.includes('--shipped-permissions');
const live = process.argv.includes('--live');
const out = live ? 'dist-live' : !api ? 'dist' : narrow ? 'dist-test-click' : 'dist-test';

const ICONS = Object.fromEntries([16, 32, 48, 128].map(n => [n, `icons/icon${n}.png`]));

const manifest = {
  manifest_version: 3,
  name: 'Quizpilot',
  version: '1.0.0',
  description: 'Works through practice quizzes in the current tab when you click it.',
  minimum_chrome_version: '123',
  permissions: ['activeTab', 'scripting', 'sidePanel', 'storage'],
  host_permissions: ['https://generativelanguage.googleapis.com/*'],
  background: { service_worker: 'background.js' },
  icons: ICONS,
  action: { default_title: 'Run Quizpilot on this tab', default_icon: ICONS },
};
// Most tests open the panel directly, without the toolbar click that grants access, so they need it up front.
if (api) manifest.host_permissions = narrow ? ['http://127.0.0.1/*'] : ['<all_urls>'];
if (live) manifest.host_permissions = ['<all_urls>'];  // the screenshot needs this without the toolbar click

rmSync(out, { recursive: true, force: true });
mkdirSync(out);
await build({
  entryPoints: ['src/panel.js'], bundle: true, format: 'esm', minify: !api, target: 'chrome123', outfile: `${out}/panel.js`,
  define: { SOLVER_OPTIONS: JSON.stringify(api ? { baseURL: api, maxRetries: 0, timeoutMs: 8000 } : {}) },
});
for (const f of ['page.js', 'background.js', 'panel.html', 'icons']) cpSync(`src/${f}`, `${out}/${f}`, { recursive: true });
writeFileSync(`${out}/manifest.json`, JSON.stringify(manifest, null, 2));
console.log(`built ${out}`);
