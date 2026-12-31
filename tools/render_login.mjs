import { chromium } from 'playwright-core';
import fs from 'node:fs';
const DIR = 'E:/tmp/tmall-genie-llm-gateway/.runtime';
const proxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '';
const email = process.env.RENDER_EMAIL || '';
const password = process.env.RENDER_PASS || '';
if (!email || !password) { console.error('missing creds'); process.exit(2); }

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  proxy: proxy ? { server: proxy } : undefined,
  args: ['--ignore-certificate-errors', '--disable-blink-features=AutomationControlled'],
});
const ctx = await browser.newContext({
  viewport: { width: 1360, height: 900 }, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
});
const page = await ctx.newPage();
await page.goto('https://dashboard.render.com/login', { waitUntil: 'commit', timeout: 45000 });
await page.waitForTimeout(5000);

for (const t of ['全部接受', 'Accept all', 'Accept All']) {
  const b = page.getByRole('button', { name: t }).first();
  if (await b.count().catch(() => 0)) { await b.click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(500);

const emailBox = page.locator('input[type="email"], #auth-email').first();
await emailBox.waitFor({ timeout: 20000 });
await emailBox.fill(email);
await page.locator('input[type="password"]').first().fill(password);
await page.waitForTimeout(800);
await page.screenshot({ path: DIR + '/login-filled.png' });

const frames = page.frames().filter(f => f.url().includes('hcaptcha'));
console.log('hcaptcha frames:', frames.length);
for (const f of frames) {
  const box = f.locator('#checkbox, [role="checkbox"]').first();
  if (await box.count().catch(() => 0)) { await box.click({ timeout: 4000 }).catch(() => {}); }
}

await page.getByRole('button', { name: /^\s*Sign in\s*$/ }).first().click({ timeout: 15000 }).catch(async (e) => {
  console.log('sign-in click fallback:', String(e).slice(0, 120));
  await page.locator('button[type="submit"]:has-text("Sign in")').first().click({ timeout: 8000 }).catch(() => {});
});

await page.waitForTimeout(10000);
console.log('URL AFTER:', page.url());
console.log('TITLE:', await page.title());
await page.screenshot({ path: DIR + '/login-after.png' });
const text = await page.evaluate(() => document.body.innerText || '');
console.log('TEXT:', text.replace(/\n{2,}/g, '\n').slice(0, 1000));
const state = await ctx.storageState();
fs.writeFileSync(DIR + '/render-state.json', JSON.stringify(state));
await browser.close();
