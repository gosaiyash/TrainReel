// Clean screenshots of each step for the README (no demo cursor or captions), from the top of each page.
// Usage: node scripts/screenshots.mjs <app url> <output dir>   (a project that is already processed)
import { chromium } from 'playwright-core';
import { join } from 'node:path';

const BASE = process.argv[2] ?? 'http://127.0.0.1:8766';
const OUT = process.argv[3] ?? '../docs/media';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const settle = () => page.waitForTimeout(1500);

async function open(path) {
  await page.goto(BASE + path, { waitUntil: 'networkidle' });
  await settle();
}

await open('/sources');
await page.screenshot({ path: join(OUT, '01-footage.png') });

await open('/process');
await page.screenshot({ path: join(OUT, '02-process.png') });

await open('/review');
await page.locator('app-clip-card').nth(1).locator('.name').click();
await page.mouse.move(700, 600); // no hover state in the shot
await page.waitForTimeout(2500); // let the preview videos start
await page.screenshot({ path: join(OUT, '03-review.png') });

await open('/export');
await page.screenshot({ path: join(OUT, '04-export.png') });
await page.getByRole('button', { name: 'Summary' }).first().click();
await settle();
await page.screenshot({ path: join(OUT, '05-summary.png') });

await browser.close();
console.log('saved 5 screenshots to', OUT);
