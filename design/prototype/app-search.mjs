// Spec E2E step 1, search for a company: Ctrl K opens the search, typing queries the SEC company index through the API,
// Enter opens the first match, and the options shown agree with what the API returns for the same query.
// Usage: node app-search.mjs <outdir>
import { chromium } from 'playwright-core';
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const out = process.argv[2];
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`); });
let failed = 0;
const check = (ok, what) => { console.log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };

await page.goto(B + '/', { waitUntil: 'networkidle' });
await page.keyboard.press('Control+k');
const dialog = page.getByRole('dialog');
await dialog.waitFor({ timeout: 3000 });
check(await dialog.isVisible(), 'Ctrl K opens the company search');
await page.keyboard.type('microsoft');
await page.locator('[role="option"]').first().waitFor({ timeout: 8000 });
const opts = (await page.locator('[role="option"]').allInnerTexts()).map((o) => o.replace(/\s+/g, ' '));
const api = await (await fetch(A + '/companies/search?q=microsoft')).json();
const first = (api.items ?? api)[0];
check(opts.length > 0 && opts[0].includes(first.name), `first option "${opts[0]?.slice(0, 40)}" matches the API's first hit ${first.name} (CIK ${first.cik})`);
await page.screenshot({ path: `${out}/flow-search.png` });
await page.keyboard.press('Enter');
await page.waitForURL(/\/companies\/\d+/, { timeout: 8000 });
check(page.url().endsWith(`/companies/${first.cik}`), `Enter opened ${page.url().split(B)[1]}`);
const shown = await page.waitForFunction(() => /MICROSOFT/i.test(document.querySelector('h1')?.textContent ?? ''), null, { timeout: 8000 }).then(() => true, () => false);
check(shown, 'the company workspace shows the company');

console.log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
console.log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed || problems.length ? 1 : 0);
