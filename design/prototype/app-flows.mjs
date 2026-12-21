// Interaction checks against the running app (Vite 5180 + API 8020). Real clicks, real API writes.
import { chromium } from 'playwright-core';
const out = process.argv[2];
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.request().method()} ${r.url()}`); });
const B = 'http://127.0.0.1:5180';
const log = (...a) => console.log(...a);

// 1. Review queue: decide with the keyboard, see the toast, undo it.
await page.goto(B + '/review', { waitUntil: 'networkidle' });
const first = await page.locator('[aria-current="true"] .ident').first().innerText();
log('queue selected', first);
await page.keyboard.press('j');
await page.waitForTimeout(300);
log('after J', await page.locator('[aria-current="true"] .ident').first().innerText());
await page.keyboard.press('k');
await page.waitForTimeout(300);
await page.keyboard.press('l');           // mark as legitimate change
await page.waitForSelector('text=Undo', { timeout: 5000 });
await page.screenshot({ path: `${out}/flow-queue-decided.png` });
log('toast:', (await page.locator('[role="status"]').allInnerTexts()).join(' | ').slice(0, 200));
await page.getByRole('button', { name: 'Undo', exact: true }).first().click();
await page.waitForTimeout(1200);
log('toast after undo:', (await page.locator('[role="status"]').allInnerTexts()).join(' | ').slice(0, 200));

// 2. Evidence: confirm with a note, then check history; then undo last decision.
await page.goto(B + '/investigations/1/findings/2', { waitUntil: 'networkidle' });
await page.locator('textarea').first().fill('Checked against the debt note; reclassification between current and non-current.');
await page.getByRole('button', { name: /^Confirm/ }).click();
await page.waitForTimeout(1500);
await page.screenshot({ path: `${out}/flow-evidence-confirmed.png`, fullPage: true });
const api = async (u) => (await (await fetch('http://127.0.0.1:8020/api' + u)).json());
log('F-0002 after confirm (API):', (await api('/findings/2')).status);
const undoLast = page.getByRole('button', { name: /Undo last decision/ });
if (await undoLast.count()) { await undoLast.click(); await page.waitForTimeout(1500); log('F-0002 after rail undo (API):', (await api('/findings/2')).status, '| undo button still offered:', await undoLast.count()); }
log('F-0001 after toast undo (API):', (await api('/findings/1')).status);

// 3. Filing reader: open Risk Factors, click a claim.
await page.goto(B + '/filings/0000320193-24-000123', { waitUntil: 'networkidle' });
await page.getByRole('button', { name: /Item 1A\. Risk Factors/ }).click();
await page.waitForTimeout(1500);
log('section header:', await page.locator('text=/claims in this section/').first().innerText());
const claims = page.locator('.source [role="button"]');
log('underlined claims rendered:', await claims.count());
await claims.nth(3).click();
await page.waitForTimeout(300);
await page.screenshot({ path: `${out}/flow-filing-claim.png` });

// 4. Investigation filters reflected in URL.
await page.goto(B + '/investigations/1?category=omission', { waitUntil: 'networkidle' });
log('omission rows:', await page.locator('ol li a[href*="/findings/"]').count());

log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
await browser.close();
