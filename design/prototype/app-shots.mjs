// Screenshots of the running app (Vite on 5180) with Edge via playwright-core. Logs console errors and failed requests.
// Usage: node app-shots.mjs <outdir> <width> <path>[=name] ...
import { chromium } from 'playwright-core';
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const [,, outdir, width, ...routes] = process.argv;
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: +width, height: 1000 } });
const problems = [];
page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') problems.push(`console.${m.type()}: ${m.text().slice(0, 300)}`); });
page.on('pageerror', (e) => problems.push(`pageerror: ${e.message.slice(0, 300)}`));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`); });
for (const r of routes) {
  const cut = r.lastIndexOf('=');
  const [p, name] = cut > 0 ? [r.slice(0, cut), r.slice(cut + 1)] : [r, undefined];
  await page.goto(B + p, { waitUntil: 'networkidle' });
  await page.waitForTimeout(700);
  const file = `${outdir}/${name ?? p.replace(/[^a-z0-9]+/gi, '_')}-${width}.png`;
  await page.screenshot({ path: file, fullPage: true });
  console.log('saved', file);
}
console.log(problems.length ? 'PROBLEMS:\n' + [...new Set(problems)].join('\n') : 'no console errors or failed requests');
await browser.close();
process.exit(problems.length ? 1 : 0);
