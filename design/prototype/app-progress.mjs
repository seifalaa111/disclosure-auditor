// Watches the results page during a real re-run: is the progress view shown, and does the page settle by itself?
import { chromium } from 'playwright-core';
const [,, out, inv] = process.argv;
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
await page.goto(`http://127.0.0.1:5180/investigations/${inv}`, { waitUntil: 'networkidle' });
const before = await page.locator('text=/Run \\d+, finished/').first().innerText();
await page.getByRole('button', { name: /^Re-run$/ }).click();
let seen = null; const t0 = Date.now();
while (Date.now() - t0 < 60000) {
  if (!seen && await page.getByText(/Run \d+ in progress/).count()) { seen = Date.now() - t0; await page.screenshot({ path: `${out}/e2e-run-progress.png` }); }
  const now = await page.locator('text=/Run \\d+, finished/').first().innerText().catch(() => '');
  if (seen && now && now !== before) break;
  await page.waitForTimeout(100);
}
console.log('before:', before.slice(0, 40), '| progress view seen at', seen, 'ms | after:', (await page.locator('text=/Run \\d+, finished/').first().innerText()).slice(0, 40), 'at', Date.now() - t0, 'ms');
await browser.close();
