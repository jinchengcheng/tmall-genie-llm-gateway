import { chromium } from 'playwright-core';
import fs from 'node:fs';
const proxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '';
const DIR = 'E:/tmp/tmall-genie-llm-gateway/.runtime';
fs.mkdirSync(DIR, { recursive: true });
const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  proxy: proxy ? { server: proxy } : undefined,
  args: ['--ignore-certificate-errors', '--disable-blink-features=AutomationControlled'],
});
const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: 'zh-CN',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36' });
const page = await ctx.newPage();
await page.goto('https://dashboard.render.com/login', { waitUntil: 'commit', timeout: 30000 });
await page.waitForTimeout(6000);
console.log('URL:', page.url(), 'TITLE:', await page.title());
await page.screenshot({ path: DIR + '/render-login.png' });
const text = await page.evaluate(() => document.body.innerText);
console.log('TEXT:\n' + text.slice(0, 1200));
const els = await page.evaluate(() =>
  [...document.querySelectorAll('input,button,a,iframe')].map(e => ({
    tag: e.tagName, type: e.type || '', name: e.name || '', id: e.id || '',
    ph: (e.placeholder || '').slice(0, 30), text: (e.innerText || '').trim().slice(0, 30),
    href: (e.href || '').slice(0, 80), src: (e.src || '').slice(0, 80),
  })).filter(e => e.tag !== 'A' || e.text)
);
console.log('ELS:', JSON.stringify(els, null, 0));
fs.writeFileSync(DIR + '/render-login.html', await page.content());
await browser.close();
