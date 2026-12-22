// The three demo moments of docs/DEMO.md, run against the real app (Vite 5180 + API 8020) and real SEC EDGAR:
//   1. normal use: an investigation's chronology and findings, then one finding with its verified evidence
//   2. a difficult case: a finding where the engine abstains (insufficient evidence) and says why
//   3. graceful failure: a company that files 20-F instead of 10-K; the app says what is missing, nothing breaks,
//      and the API refuses an investigation with a clear message
// Every step is checked through the API, not only by what the page shows. Screenshots go to <outdir>.
// Usage: node app-demo.mjs <outdir> [normal_investigation_id=8] [difficult_investigation_id=10] [foreign_cik=0001094517]
import { chromium } from 'playwright-core';
const [,, out, NORMAL = '8', HARD = '10', FOREIGN = '0001094517'] = process.argv;
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const api = async (u, init) => { const r = await fetch(A + u, init); return { status: r.status, body: await r.json().catch(() => null) }; };
const t0 = Date.now();
const log = (...a) => console.log(`[${((Date.now() - t0) / 1000).toFixed(0).padStart(4)}s]`, ...a);
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
// A 404 for a company not yet in the library is how the app learns it must fetch the index: expected.
page.on('response', (r) => { if (r.status() >= 400 && !(r.status() === 404 && r.url().endsWith(`/api/companies/${FOREIGN}`))) problems.push(`HTTP ${r.status()} ${r.request().method()} ${r.url()}`); });
let failed = 0;
const check = (ok, what) => { log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };

// 1. Normal use
const inv = (await api(`/investigations/${NORMAL}`)).body;
check(inv?.latest_run?.status === 'succeeded', `investigation ${NORMAL} (${inv?.title}) has a finished run`);
await page.goto(`${B}/investigations/${NORMAL}`, { waitUntil: 'networkidle' });
await page.getByText(inv.title.split(':')[0]).first().waitFor({ timeout: 20000 });
await page.screenshot({ path: `${out}/demo-1a-investigation.png`, fullPage: true });
const changes = (await api(`/findings?investigation=${NORMAL}&category=material_change&page_size=5`)).body;
const f1 = changes.items[0];
await page.goto(`${B}/investigations/${NORMAL}/findings/${f1.id}`, { waitUntil: 'networkidle' });
const ev1 = (await api(`/findings/${f1.id}/evidence`)).body;
const quotes1 = (ev1.items ?? ev1).filter((e) => e.verified && e.quote);
// A quote may be a table row, stored as "cell | cell" and shown as separate cells: compare without separators.
const norm = (t) => t.replace(/[|\s]+/g, ' ').trim();
const pageText1 = norm(await page.locator('body').innerText());
const shown1 = quotes1.filter((q) => pageText1.includes(norm(q.quote).slice(0, 60))).length;
const marks1 = await page.getByText('Quote verified against the filing text').count();
check(quotes1.length >= 2 && shown1 === quotes1.length && marks1 >= 2, `${f1.display_id} shows its ${quotes1.length} verified quotes (${shown1} found on the page, ${marks1} verified marks)`);
check(/unreviewed/i.test(await page.locator('body').innerText()), `${f1.display_id} is unreviewed until an analyst acts`);
await page.screenshot({ path: `${out}/demo-1b-evidence.png`, fullPage: true });

// 2. Difficult case: the engine abstains
const hard = (await api(`/findings?investigation=${HARD}&category=insufficient_evidence&page_size=5`)).body;
check(hard.total > 0, `investigation ${HARD} has ${hard.total} insufficient-evidence findings`);
const f2 = hard.items[0];
const full2 = (await api(`/findings/${f2.id}`)).body;
await page.goto(`${B}/investigations/${HARD}/findings/${f2.id}`, { waitUntil: 'networkidle' });
const body2 = await page.locator('body').innerText();
check(/insufficient evidence/i.test(body2), `${f2.display_id} is presented as insufficient evidence, not as a contradiction`);
const reason = (full2.contextual_reasons?.[0]?.text || full2.explanation || '').slice(0, 30);
check(reason.length > 0 && body2.includes(reason), `${f2.display_id} states why it abstains: "${reason}..."`);
await page.screenshot({ path: `${out}/demo-2-abstain.png`, fullPage: true });

// 3. Graceful failure: a 20-F filer
await page.goto(`${B}/companies/${FOREIGN}`, { waitUntil: 'networkidle' });
const fetchBtn = page.getByRole('button', { name: /Fetch filing index/ });
if (await fetchBtn.count()) { await fetchBtn.click(); log('filing index requested from SEC EDGAR'); }
await page.getByText('No annual reports (10-K) in the fetched index.').waitFor({ timeout: 180000 });
const co = (await api(`/companies/${FOREIGN}`)).body;
check(!!co?.name, `company ${co?.name} is in the library; the page says it has no 10-K reports`);
await page.screenshot({ path: `${out}/demo-3a-no-10k.png`, fullPage: true });
await page.goto(`${B}/investigations/new?cik=${FOREIGN}`, { waitUntil: 'networkidle' });
await page.getByText(/Fewer than two annual reports are known/).waitFor({ timeout: 20000 });
check(true, 'new investigation page explains why it cannot start');
await page.screenshot({ path: `${out}/demo-3b-cannot-start.png`, fullPage: true });
const refused = await api('/investigations', { method: 'POST', headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ cik: FOREIGN, topic_key: 'debt', fiscal_year_from: 2023, fiscal_year_to: 2025 }) });
check(refused.status === 409 && /two annual reports/.test(refused.body?.error?.message ?? ''), `API refuses with 409: ${refused.body?.error?.message}`);

check(problems.length === 0, `no page errors or unexpected failed requests (${problems.length})`);
for (const p of problems) log('  ', p);
await browser.close();
log(failed ? `${failed} FAILED` : 'ALL PASS');
process.exit(failed ? 1 : 0);
