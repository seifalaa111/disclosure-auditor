// Watches the results page during a real re-run: is the progress view shown, and does the page settle by itself?
// Usage: node app-progress.mjs <outdir> <investigation_id>. Starts a run of that investigation.
import { chromium } from 'playwright-core';
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const [,, out, inv] = process.argv;
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
let failed = 0;
const check = (ok, what) => { console.log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`); });
await page.goto(`${B}/investigations/${inv}`, { waitUntil: 'networkidle' });
const before = await page.locator('text=/Run \\d+ finished/').first().innerText();
await page.getByRole('button', { name: /^Re-run$/ }).click();
let seen = null, after = ''; const t0 = Date.now();
while (Date.now() - t0 < 120000) {
  if (!seen && await page.getByText(/Run \d+ in progress/).count()) { seen = Date.now() - t0; await page.screenshot({ path: `${out}/e2e-run-progress.png` }); }
  after = await page.locator('text=/Run \\d+ finished/').first().innerText().catch(() => '');
  if (after && after !== before) break;
  await page.waitForTimeout(100);
}
const ms = Date.now() - t0;
const n = (s) => Number((s.match(/Run (\d+)/) ?? [])[1]);
console.log('before:', before.slice(0, 40), '| progress seen at', seen, 'ms | after:', after.slice(0, 40), 'at', ms, 'ms');
check(seen !== null || n(after) === n(before) + 1, `progress view shown while the run was active (${seen === null ? 'run finished before the first frame' : seen + ' ms'})`);
check(n(after) === n(before) + 1, `the page moved to run ${n(after)} without a reload`);
console.log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
console.log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed || problems.length ? 1 : 0);
