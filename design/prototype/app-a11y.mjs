// Accessibility audit of every screen against the running app, with no extra packages:
//   - structure: one h1, a main landmark, the navigation landmark, a skip link as the first Tab stop
//   - names: the browser's own accessibility tree (Playwright ariaSnapshot) has no unnamed button, link, field, tab or option
//   - keyboard: a Tab walk visits only visible elements, in document order, each with a visible focus indicator;
//     no positive tabindex anywhere
//   - dialogs: the search dialog takes focus, Escape closes it and focus returns to where it was
//   - contrast: WCAG ratios of the text colour tokens on the surfaces they are used on
// Usage: node app-a11y.mjs [outdir]
import { chromium } from 'playwright-core';
const B = process.env.APP_URL ?? 'http://127.0.0.1:5180', A = (process.env.API_URL ?? 'http://127.0.0.1:8020') + '/api';
const api = async (u) => (await fetch(A + u)).json();
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
let failed = 0;
const check = (ok, what) => { console.log(ok ? 'PASS' : 'FAIL', what); if (!ok) failed++; };

const finding = (await api('/findings?investigation=1&page_size=1')).items[0].id;
const omission = (await api('/findings?investigation=1&category=omission&page_size=1')).items[0]?.id ?? finding;
// Any processed 10-K and its company, so the script runs on whatever the database holds (CIK overrides).
const filing = (await api(`/filings?${process.env.CIK ? `cik=${process.env.CIK}&` : ''}form=10-K&status=processed&page_size=1`)).items[0];
const acc = filing.accession_number, cik = filing.company.cik;
const pages = {
  Desk: '/', 'Review queue': '/review', Investigations: '/investigations', Investigation: '/investigations/1',
  'Investigation findings': '/investigations/1?tab=findings', 'Evidence (figure)': `/investigations/1/findings/${finding}`,
  'Evidence (omission)': `/investigations/1/findings/${omission}`, Companies: '/companies', Company: `/companies/${cik}`,
  'New investigation': `/investigations/new?cik=${cik}`, 'Filing library': '/filings', Filing: `/filings/${acc}`,
  'Filing tables': `/filings/${acc}?tab=tables`, Settings: '/settings',
};
const ROLES = 'button|link|textbox|combobox|checkbox|radio|tab|option|searchbox|spinbutton|switch|menuitem';

for (const [name, path] of Object.entries(pages)) {
  await page.goto(B + path, { waitUntil: 'networkidle' });
  await page.waitForTimeout(400);
  const s = await page.evaluate(() => ({
    h1: document.querySelectorAll('h1').length,
    main: document.querySelectorAll('main, [role="main"]').length,
    nav: document.querySelectorAll('nav, [role="navigation"], aside[aria-label="Navigation"]').length,
    positive: [...document.querySelectorAll('[tabindex]')].filter((e) => Number(e.getAttribute('tabindex')) > 0).length,
    ids: (() => { const seen = new Set(), dup = new Set(); document.querySelectorAll('[id]').forEach((e) => { if (seen.has(e.id)) dup.add(e.id); seen.add(e.id); }); return [...dup]; })(),
  }));
  const tree = await page.locator('body').ariaSnapshot();
  const unnamed = tree.split('\n').filter((l) => new RegExp(`^\\s*- (${ROLES})(\\s*\\[[^\\]]*\\])?:?\\s*$`).test(l));
  // Tab walk from the top of the page.
  await page.evaluate(() => { window.scrollTo(0, 0); document.activeElement?.blur(); });
  const stops = [];
  for (let i = 0; i < 45; i++) {
    await page.keyboard.press('Tab');
    const st = await page.evaluate(() => {
      const e = document.activeElement;
      if (!e || e === document.body) return null;
      const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
      const ring = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow && cs.boxShadow !== 'none');
      const all = [...document.querySelectorAll('*')];
      return { idx: all.indexOf(e), visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden', ring, label: (e.getAttribute('aria-label') || e.textContent || e.tagName).trim().replace(/\s+/g, ' ').slice(0, 40) };
    });
    if (!st) break;
    stops.push(st);
  }
  const hidden = stops.filter((x) => !x.visible);
  const noRing = stops.filter((x) => x.visible && !x.ring);
  let backwards = 0;
  for (let i = 1; i < stops.length; i++) if (stops[i].idx < stops[i - 1].idx) backwards++;
  const skipFirst = /Skip to main content/.test(stops[0]?.label ?? '');
  const ok = s.h1 === 1 && s.main === 1 && s.nav >= 1 && s.positive === 0 && !s.ids.length && !unnamed.length && !hidden.length && !noRing.length && backwards === 0 && skipFirst;
  check(ok, `${name}: h1 ${s.h1}, main ${s.main}, unnamed controls ${unnamed.length}, duplicate ids ${s.ids.length}, ${stops.length} Tab stops (hidden ${hidden.length}, no focus ring ${noRing.length}, out of order ${backwards}), skip link first ${skipFirst}`);
  if (!ok) {
    if (unnamed.length) console.log('   unnamed:', unnamed.slice(0, 6).map((l) => l.trim()).join(' | '));
    if (s.ids.length) console.log('   duplicate ids:', s.ids.slice(0, 6).join(', '));
    if (hidden.length) console.log('   hidden stops:', hidden.slice(0, 6).map((x) => x.label).join(' | '));
    if (noRing.length) console.log('   no ring:', noRing.slice(0, 6).map((x) => x.label).join(' | '));
  }
}

// Search dialog: focus moves in, Escape closes, focus returns.
await page.goto(B + '/', { waitUntil: 'networkidle' });
const opener = page.getByRole('button', { name: /Search companies/ }).first();
await opener.focus();
await page.keyboard.press('Enter');
await page.waitForTimeout(400);
const inDialog = await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));
await page.keyboard.press('Escape');
await page.waitForTimeout(400);
const back = await page.evaluate(() => /Search companies/.test(document.activeElement?.textContent ?? ''));
check(inDialog && back, `search dialog takes focus (${inDialog}) and returns it on Escape (${back})`);

// Contrast of the text tokens on their surfaces (WCAG 2.x relative luminance).
const lum = (hex) => { const c = hex.match(/\w\w/g).map((x) => parseInt(x, 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const pairs = [
  ['ink-500 secondary text on paper', '#56667a', '#eef1f4'], ['ink-500 on sheet', '#56667a', '#ffffff'], ['ink-600 on paper-2', '#45556a', '#f6f8fa'],
  ['link v700 on sheet', '#0b5c57', '#ffffff'], ['link v700 on paper', '#0b5c57', '#eef1f4'], ['warn on sheet', '#925700', '#ffffff'],
  ['err on sheet', '#b3261e', '#ffffff'], ['ok on sheet', '#2a7148', '#ffffff'], ['rail text on rail', '#b6c2d0', '#0d1a2b'], ['placeholder ink-500 on sheet', '#56667a', '#ffffff'],
];
for (const [n, fg, bg] of pairs) { const r = ratio(fg, bg); check(r >= 4.5, `contrast ${n}: ${r.toFixed(2)} (AA 4.5)`); }

console.log(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await browser.close();
process.exit(failed ? 1 : 0);
