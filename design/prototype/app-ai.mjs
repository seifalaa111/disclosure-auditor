// One real explanation request through the UI (provider from the server's .env). Uses provider quota.
// Usage: node app-ai.mjs <outdir> <finding_id>. Exit 0 pass, 1 fail, 2 skipped (provider outage or quota: not a pass).
import { chromium } from 'playwright-core';
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const [,, out, fid] = process.argv;
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
let failed = 0;
const check = (ok, what) => { console.log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`); });
const f = await (await fetch(`${A}/findings/${fid}`)).json();
await page.goto(`${B}/investigations/${f.investigation_id}/findings/${fid}`, { waitUntil: 'networkidle' });
const t0 = Date.now();
const answer = page.waitForResponse((r) => r.url().includes(`/api/findings/${fid}/explain`) && r.request().method() === 'POST', { timeout: 90000 });
await page.getByRole('button', { name: /Draft explanation|Try again/ }).click();
const llm = (await (await answer).json()).llm ?? {};
await page.waitForFunction(() => !document.body.innerText.includes('Drafting'), null, { timeout: 90000 });
await page.waitForTimeout(800);
const panel = page.locator('section[aria-labelledby^="ai-"]');
console.log('seconds', ((Date.now() - t0) / 1000).toFixed(1), '| status', llm.status, llm.error_kind ?? '', '| model', llm.model ?? '');
await panel.screenshot({ path: `${out}/ai-explained.png` });
const outage = ['unavailable', 'rate_limited', 'quota', 'timeout', 'network'].includes(llm.error_kind);
if (llm.status === 'failed' && outage) {
  console.log(`SKIP provider outage (${llm.error_kind}): not a pass`);
  await browser.close();
  process.exit(2);
}
check(llm.status === 'ok', `explanation status ${llm.status}`);
check((llm.quotes ?? []).length > 0, `${(llm.quotes ?? []).length} quotes, each verified against the evidence by the server`);
const shown = (await panel.innerText()).replace(/\s+/g, ' ');
check(!!llm.summary && shown.includes(String(llm.summary).replace(/\s+/g, ' ').slice(0, 60)), 'the panel shows the returned summary under the Advisory label');
console.log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
console.log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed || problems.length ? 1 : 0);
