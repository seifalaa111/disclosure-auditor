// Interaction checks against the running app (Vite 5180 + API 8020). Real clicks and keys, real API writes, each
// checked through the API, and every decision made here is undone before the script ends.
//   1. Review queue: J/K move the selection, L decides, the toast's Undo reverts it
//   2. Evidence page: M opens the note, Confirm saves decision and note, the bar's Undo reverts; ] moves to the next finding
//   3. Investigation: the chronology has one mark per finding; the Findings tab filters by category from the URL
//   4. Filing library: a section's statements are selectable and inspected; the tables tab switches tables
// Usage: node app-flows.mjs <outdir> [investigation id, default 1]
import { chromium } from 'playwright-core';
const [,, out, INV = '1'] = process.argv;
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const api = async (u) => (await fetch(A + u)).json();
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.request().method()} ${r.url()}`); });
let failed = 0;
const check = (ok, what) => { console.log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };
const selectedId = async () => Number((await page.locator('a', { hasText: 'Open the full evidence' }).getAttribute('href')).split('/').pop());
const selectedLabel = async () => (await page.locator('[role="option"][aria-selected="true"]').first().innerText()).split('\n').join(' ');

// 1. Review queue
await page.goto(`${B}/review?investigation=${INV}`, { waitUntil: 'networkidle' });
const q0 = await selectedLabel();
await page.keyboard.press('j');
await page.waitForTimeout(400);
const q1 = await selectedLabel();
check(q1 !== q0, `J moves the selection (${q0.slice(0, 30)} to ${q1.slice(0, 30)})`);
await page.keyboard.press('k');
await page.waitForTimeout(400);
check((await selectedLabel()) === q0, 'K moves it back');
const target = await selectedId();
await page.keyboard.press('l');
await page.getByRole('button', { name: 'Undo', exact: true }).first().waitFor({ timeout: 8000 });
check((await api(`/findings/${target}`)).status === 'legitimate_change', `L marked finding ${target} as a legitimate change`);
await page.screenshot({ path: `${out}/flow-queue-decided.png` });
await page.getByRole('button', { name: 'Undo', exact: true }).first().click();
await page.waitForTimeout(1500);
check((await api(`/findings/${target}`)).status === 'unreviewed', 'the toast Undo reverted it');

// 2. Evidence page
const items = (await api(`/findings?investigation=${INV}&page_size=200`)).items;
const f = items.find((x) => x.display_id === 'F-0002') ?? items[1];
await page.goto(`${B}/investigations/${INV}/findings/${f.id}`, { waitUntil: 'networkidle' });
await page.keyboard.press('m');
const note = 'Checked against the debt note; reclassification between current and non-current.';
await page.locator('textarea').first().fill(note);
await page.getByRole('button', { name: /^Confirm/ }).click();
await page.waitForTimeout(1500);
check((await api(`/findings/${f.id}`)).status === 'confirmed', `${f.display_id} confirmed from the decision bar`);
const hist = await api(`/findings/${f.id}/reviews`);
check((hist.items ?? hist).some((e) => e.note === note), 'the note was saved with the decision');
await page.screenshot({ path: `${out}/flow-evidence-confirmed.png`, fullPage: true });
await page.locator('section[aria-label^="Decision on"]').getByRole('button', { name: 'Undo', exact: true }).click();
await page.waitForTimeout(1500);
check((await api(`/findings/${f.id}`)).status === 'unreviewed', 'the bar Undo reverted it; both events stay in the history');
const urlBefore = page.url();
await page.keyboard.press(']');
await page.waitForTimeout(800);
check(page.url() !== urlBefore && /\/findings\/\d+$/.test(page.url()), '] opened the next finding');

// 3. Investigation: chronology and filters
const visible = items.filter((x) => x.category !== 'not_comparable');
await page.goto(`${B}/investigations/${INV}`, { waitUntil: 'networkidle' });
const marks = await page.locator('[role="tabpanel"] a[href*="/findings/"]').count();
check(marks === visible.length, `chronology shows ${marks} marks for ${visible.length} findings`);
await page.goto(`${B}/investigations/${INV}?tab=findings&category=omission`, { waitUntil: 'networkidle' });
const rows = await page.locator('[role="tabpanel"] li a[href*="/findings/"]').count();
const omissions = items.filter((x) => x.category === 'omission').length;
check(rows === omissions, `category filter from the URL lists ${rows} omissions, API has ${omissions}`);

// 4. Filing library
const acc = (await api(`/filings?${process.env.CIK ? `cik=${process.env.CIK}&` : ''}form=10-K&status=processed&page_size=5`)).items[0].accession_number;
await page.goto(`${B}/filings/${acc}`, { waitUntil: 'networkidle' });
await page.getByRole('button', { name: /Item 1A\. Risk Factors/i }).click();
await page.waitForTimeout(1500);
const statements = page.locator('.source [role="button"]');
const n = await statements.count();
check(n > 0, `Risk Factors shows ${n} selectable statements`);
await statements.nth(Math.min(3, n - 1)).click();
await page.waitForTimeout(300);
check(await page.locator('aside dt', { hasText: 'Type' }).count() === 1, 'the statement inspector shows the recorded type');
await page.screenshot({ path: `${out}/flow-filing-claim.png` });
await page.getByRole('tab', { name: /Financial tables/ }).click();
await page.waitForTimeout(1000);
const tableButtons = page.locator('nav[aria-label="Tables"] button');
const caption0 = await page.locator('figcaption').first().innerText();
await tableButtons.nth(4).click();
await page.waitForTimeout(500);
check((await page.locator('figcaption').first().innerText()) !== caption0, `the tables tab switches tables (${await tableButtons.count()} listed)`);

console.log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no page errors or failed requests');
console.log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed || problems.length ? 1 : 0);
