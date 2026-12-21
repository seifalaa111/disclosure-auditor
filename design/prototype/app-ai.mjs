// One real explanation request through the UI (provider from the server's .env). Reports what the panel shows.
import { chromium } from 'playwright-core';
const [,, out, fid] = process.argv;
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`); });
await page.goto(`http://127.0.0.1:5180/investigations/1/findings/${fid}`, { waitUntil: 'networkidle' });
const t0 = Date.now();
await page.getByRole('button', { name: /Draft explanation|Try again/ }).click();
await page.waitForFunction(() => !document.body.innerText.includes('Drafting'), null, { timeout: 90000 });
await page.waitForTimeout(800);
const panel = page.locator('section[aria-labelledby^="ai-"]');
console.log('seconds', ((Date.now() - t0) / 1000).toFixed(1));
console.log((await panel.innerText()).slice(0, 1500));
await panel.screenshot({ path: `${out}/ai-explained.png` });
console.log(problems.length ? 'PROBLEMS:\n' + problems.join('\n') : 'no failed requests');
await browser.close();
