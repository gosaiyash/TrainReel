// Records a real walkthrough of the TrainReel app (Playwright, Edge) and screenshots of each step.
// Usage: node scripts/record-demo.mjs <app url> <output dir>
// The app should be a fresh project with a few licensed videos in its footage folder.
// Waits for long tasks are logged to waits.json so the video can be sped up there afterwards.
import { chromium } from 'playwright-core';
import { mkdirSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const BASE = process.argv[2] ?? 'http://127.0.0.1:8766';
const OUT = process.argv[3] ?? '../docs/media';
const SIZE = { width: 1440, height: 900 };
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const context = await browser.newContext({ viewport: SIZE, recordVideo: { dir: OUT, size: SIZE } });

// A visible cursor and a caption bar, re-added on every full page load.
await context.addInitScript(() => {
  addEventListener('DOMContentLoaded', () => {
    const cur = document.createElement('div');
    cur.id = 'demo-cursor';
    cur.style.cssText = 'position:fixed;z-index:999999;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;' +
      'background:rgba(255,255,255,.9);box-shadow:0 0 0 2px rgba(0,0,0,.6);pointer-events:none;transition:transform .1s;left:-40px;top:-40px';
    document.body.appendChild(cur);
    addEventListener('mousemove', (e) => { cur.style.left = e.clientX + 'px'; cur.style.top = e.clientY + 'px'; });
    addEventListener('mousedown', () => (cur.style.transform = 'scale(.7)'));
    addEventListener('mouseup', () => (cur.style.transform = 'scale(1)'));
    const bar = document.createElement('div');
    bar.id = 'demo-caption';
    bar.style.cssText = 'position:fixed;z-index:999998;left:50%;bottom:28px;transform:translateX(-50%);max-width:900px;' +
      'padding:10px 18px;border-radius:4px;background:rgba(10,10,11,.88);color:#fff;font:500 17px/1.4 "IBM Plex Sans",sans-serif;' +
      'text-align:center;pointer-events:none;opacity:0;transition:opacity .25s';
    document.body.appendChild(bar);
  });
});

const page = await context.newPage();
const t0 = Date.now();
const waits = [];
const marks = {};
const mark = (name) => (marks[name] = (Date.now() - t0) / 1000);
const sec = () => (Date.now() - t0) / 1000;
const pause = (ms) => page.waitForTimeout(ms);

async function say(text, hold = 2600) {
  await page.evaluate((t) => {
    const b = document.getElementById('demo-caption');
    if (!b) return;
    b.textContent = t;
    b.style.opacity = t ? '1' : '0';
  }, text);
  if (text) await pause(hold);
}

async function moveTo(locator) {
  const el = page.locator(locator).first();
  await el.scrollIntoViewIfNeeded();
  const box = await el.boundingBox();
  if (box) await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 18 });
  await pause(350);
  return el;
}

async function click(locator, after = 900) {
  const el = await moveTo(locator);
  await el.click();
  await pause(after);
}

/** Wait until the app's background task finishes; logged so the video can be sped up here. */
async function waitForTask(label) {
  await page.waitForFunction(async () => (await (await fetch('/api/jobs')).json())?.state === 'running', null, { polling: 300, timeout: 20000 })
    .catch(() => {});
  const start = sec();
  for (;;) {
    const job = await page.evaluate(async () => (await fetch('/api/jobs')).json());
    if (!job || job.state !== 'running') {
      if (job?.state === 'failed') console.error(`${label} failed: ${job.error}`);
      break;
    }
    await pause(1000);
  }
  waits.push({ label, start: start + 2, end: sec() - 0.5 }); // keep ~2 s of the progress bar at normal speed
  await pause(1200);
}

const shot = (name) => page.screenshot({ path: join(OUT, name) });

// ---------- 1 Footage ----------
await page.goto(`${BASE}/sources`, { waitUntil: 'networkidle' });
await pause(800);
await say('TrainReel turns your own footage into a training dataset for video AI models.', 3200);
await moveTo('.list tbody tr:nth-child(1) td:nth-child(3)');
await say('Only videos with a license are used. Each one is listed with its license and caption file.');
await shot('01-footage.png');
await click('button:has-text("Browse")', 1600);
await say('Pick any folder on your computer.', 2200);
await page.keyboard.press('Escape');
await pause(600);

await moveTo('#commons-title');
await say('Or get openly licensed videos from Wikimedia Commons, by topic.', 2400);
await click('.pick:has-text("Rivers")', 600);
await click('button:has-text("Check availability")', 400);
await waitForTask('commons');
await moveTo('.preview');
await say('Before downloading anything, it shows what would be fetched and under which licenses.', 3200);
await shot('02-commons.png');
await click('.pick:has-text("Rivers")', 400);

// ---------- 2 Process ----------
await click('a.step[href="/process"]', 1000);
await say('Process cuts each video at scene changes and scores every clip.', 2600);
await click('button:has-text("Process 3 videos")', 600);
await say('Long tasks run in the background, with progress in the sidebar.', 1500);
await waitForTask('process');
await moveTo('.summary');
await say('A clear summary, and why clips were filtered out, in plain words.', 3000);
await shot('03-process.png');

await moveTo('#cap-title');
await click('button:has-text("Write captions")', 600);
await say('A video AI model writes a caption for each clip that passed.', 1500);
await waitForTask('captions');

const slider = await moveTo('#rule-min_aesthetic');
await slider.focus();
for (let i = 0; i < 6; i++) { await page.keyboard.press('ArrowRight'); await pause(120); }
await pause(900);
await moveTo('.preview-line');
await say('Quality rules show their effect before you save them.', 3000);
await click('button:has-text("Reset to recommended")', 800);

// ---------- 3 Review ----------
mark('review');
await click('a.step[href="/review"]', 1800);
await say('Review shows every clip as a contact sheet, with its scores in plain language.', 3000);
await click('app-clip-card:nth-child(2) .name', 1200);
await moveTo('dl.scores');
await say('Visual quality, sharpness, movement, text on screen: all graded in words you can act on.', 3200);
await page.mouse.move(700, 300, { steps: 12 });
await page.keyboard.press('a');
await say('Approve with A, reject with R, or fix a caption by hand.', 2600);
await shot('04-review.png');

// ---------- 4 Export ----------
mark('export');
await click('a.step[href="/export"]', 1200);
await click('#p-wan21', 700);
await say('Pick the model you will train. Size, frame rate and length are converted for it.', 3000);
await click('.check:has-text("Use my own")', 600);
const fps = page.locator('#c-fps');
await moveTo('#c-fps');
await fps.fill('');
await fps.pressSequentially('12', { delay: 120 });
await pause(800);
await moveTo('.result-line');
await say('Or set your own: the result is shown before you export.', 2800);
await shot('05-export.png');
await click('#ds-name', 300);
await page.locator('#ds-name').fill('');
await page.locator('#ds-name').pressSequentially('rivers_and_animals', { delay: 60 });
await click('button:has-text("Export")', 600);
await waitForTask('export');
await moveTo('.done');
await say('Clips, caption files, trainer settings and author credits, ready to train on.', 3000);
await click('button:has-text("Training summary")', 1600);
await say('Plus a training content summary in the shape of the EU AI Act template.', 3000);
await shot('06-summary.png');
await page.keyboard.press('Escape');
await click('.sheet button:has-text("Close")', 600).catch(() => {});
await say('', 0);
await pause(1200);

const video = page.video();
await context.close();
await browser.close();
const raw = await video.path();
renameSync(raw, join(OUT, 'demo-raw.webm'));
writeFileSync(join(OUT, 'waits.json'), JSON.stringify({ waits, marks }, null, 2));
console.log(`recorded ${sec().toFixed(0)} s, waits:`, waits);
