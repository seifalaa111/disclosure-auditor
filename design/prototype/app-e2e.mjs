// End to end through the UI against the real backend and real SEC EDGAR (no mocks):
//   1. a company not in the library: Fetch filing index, the page turns into the filing ledger by itself
//   2. New investigation: Fetch and process the chosen 10-Ks, the year chips reach Processed by themselves, Start
//   3. the results page shows run progress, then the chronology; the Findings tab lists what the API holds
//   4. re-run of investigation 1 after a decision: run 2 appears, the decision is carried over (then undone)
//   5. settings: change, save, discard, reset to environment defaults
// Every step is checked through the API, not only by what the page says.
// Usage: node app-e2e.mjs <outdir> <cik>
import { chromium } from 'playwright-core';
const [,, out, CIK = '0000789019'] = process.argv;
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const api = async (u) => (await fetch(A + u)).json();
const t0 = Date.now();
const log = (...a) => console.log(`[${((Date.now() - t0) / 1000).toFixed(0).padStart(4)}s]`, ...a);
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400 && !(r.status() === 404 && r.url().endsWith(`/api/companies/${CIK}`))) problems.push(`HTTP ${r.status()} ${r.request().method()} ${r.url()}`); });
let failed = 0;
const check = (ok, what) => { log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };

// 1. Company index
await page.goto(`${B}/companies/${CIK}`, { waitUntil: 'networkidle' });
const known = await page.getByText('Annual reports by fiscal year').count();
if (!known) {
  await page.getByRole('button', { name: /Fetch filing index/ }).click();
  await page.getByText('Annual reports by fiscal year').waitFor({ timeout: 180000 });
}
const co = await api(`/companies/${CIK}`);
check(!!co.name, `company in library through the UI: ${co.name}`);
await page.screenshot({ path: `${out}/e2e-1-company.png`, fullPage: true });

// 2. New investigation with fetch and process
await page.goto(`${B}/investigations/new?cik=${CIK}`, { waitUntil: 'networkidle' });
await page.getByText('What will run').waitFor();
const fetchBtn = page.getByRole('button', { name: 'Fetch and process' });
if (await fetchBtn.count()) {
  await fetchBtn.click();
  log('fetch and process requested');
}
const startBtn = page.getByRole('button', { name: /Start investigation/ });
await page.waitForFunction(() => {
  const b = [...document.querySelectorAll('button')].find((x) => x.textContent?.includes('Start investigation'));
  return b && !b.disabled;
}, null, { timeout: 900000, polling: 2000 });
const stillToProcess = (await page.locator('dt:has-text("Still to process") + dd').innerText()).trim();
check(stillToProcess === '0', `year chips reached Processed without a reload (still to process ${stillToProcess})`);
await page.screenshot({ path: `${out}/e2e-2-ready.png`, fullPage: true });
await startBtn.click();
await page.waitForURL(/\/investigations\/\d+$/, { timeout: 30000 });
const invId = Number(page.url().split('/').pop());
log('investigation created', invId);
const sawProgress = await page.getByText(/in progress/).first().isVisible().catch(() => false);
// The page leaves the progress view by itself once the run finishes: wait for its own finished line.
await page.waitForFunction(() => /Run \d+ finished/.test(document.body.innerText), null, { timeout: 900000, polling: 2000 });
const inv = await api(`/investigations/${invId}`);
check(inv.latest_run?.status === 'succeeded', `run ${inv.latest_run?.run_number} succeeded with ${inv.latest_run?.counts?.findings} findings`);
check(sawProgress || inv.current_run?.status === 'succeeded', `progress view shown while running (${sawProgress ? 'seen' : 'run finished before the first frame'})`);
check(Math.abs((inv.latest_run?.config_snapshot?.change_threshold ?? 0) - 0.05) < 1e-9, `threshold 5 percent sent as ${inv.latest_run?.config_snapshot?.change_threshold}`);
await page.getByRole('tab', { name: /Findings/ }).click();
await page.waitForTimeout(800);
const listed = await page.locator('[role="tabpanel"] li a[href*="/findings/"]').count();
const apiCount = (await api(`/findings?investigation=${invId}&page_size=1`)).total;
check(listed === apiCount, `findings list shows ${listed}, API has ${apiCount}`);
await page.screenshot({ path: `${out}/e2e-4-results.png`, fullPage: true });

// 4. Re-run with carry-over
const before = (await api('/findings?investigation=1&page_size=200')).items.find((f) => f.display_id === 'F-0003');
await page.goto(`${B}/investigations/1/findings/${before.id}`, { waitUntil: 'networkidle' });
await page.keyboard.press('c');
await page.waitForTimeout(1500);
check((await api(`/findings/${before.id}`)).status === 'confirmed', 'F-0003 confirmed with the C key');
await page.goto(`${B}/investigations/1`, { waitUntil: 'networkidle' });
const runsBefore = (await api('/investigations/1')).latest_run.run_number;
await page.getByRole('button', { name: /^Re-run$/ }).click();
await page.waitForFunction((n) => Number(/Run (\d+) finished/.exec(document.body.innerText)?.[1] ?? 0) > n, runsBefore, { timeout: 600000, polling: 1500 });
const inv1 = await api('/investigations/1');
check(inv1.latest_run.run_number === runsBefore + 1, `re-run produced run ${inv1.latest_run.run_number}`);
const after = (await api('/findings?investigation=1&page_size=200')).items.find((f) => f.fingerprint === before.fingerprint);
check(after && after.run_id === inv1.latest_run.id && after.status === 'confirmed', `decision carried over to run ${inv1.latest_run.run_number} (${after?.display_id} ${after?.status})`);
await page.getByRole('tab', { name: /Runs/ }).click();
await page.waitForTimeout(800);
check(await page.getByRole('columnheader', { name: `Run ${inv1.latest_run.run_number}` }).count() === 1, 'ledger shows the new run column');
await page.screenshot({ path: `${out}/e2e-5-rerun-ledger.png`, fullPage: true });
await page.goto(`${B}/investigations/1/findings/${after.id}`, { waitUntil: 'networkidle' });
await page.getByRole('button', { name: 'Undo', exact: true }).first().click();
await page.waitForTimeout(1500);
check((await api(`/findings/${after.id}`)).status === 'unreviewed', 'decision undone after the check');

// 5. Settings
await page.goto(`${B}/settings`, { waitUntil: 'networkidle' });
const calls = page.locator('#llm_max_calls_per_run');
const orig = await calls.inputValue();
await calls.fill('20');
await page.getByRole('button', { name: 'Save changes' }).click();
await page.waitForTimeout(1200);
let it = (await api('/settings')).items.find((i) => i.key === 'llm_max_calls_per_run');
check(it.value === 20 && it.overridden, `save stored 20 (overridden ${it.overridden})`);
await calls.fill('7');
await page.getByRole('button', { name: 'Discard' }).click();
check((await calls.inputValue()) === '20', 'discard restored the saved value in the form');
await page.getByRole('button', { name: /to environment defaults/ }).click();
await page.waitForTimeout(1500);
it = (await api('/settings')).items.find((i) => i.key === 'llm_max_calls_per_run');
check(!it.overridden && String(it.value) === orig, `reset removed the override (value back to ${it.value})`);
check(!(await api('/settings')).items.some((i) => i.overridden), 'no overrides left');

log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed || problems.length ? 1 : 0);
