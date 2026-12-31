// 打开 Render 登录页并截图/导出页面文本，供后续自动化定位元素
import { chromium } from 'playwright-core';
import fs from 'node:fs';

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PROFILE = 'E:/tmp/tmall-genie-llm-gateway/.runtime/chrome-profile';
const SHOT = 'E:/tmp/tmall-genie-llm-gateway/.runtime/render-login.png';

fs.mkdirSync('E:/tmp/tmall-genie-llm-gateway/.runtime', { recursive: true });

const proxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '';
const ctx = await chromium.launchPersistentContext(PROFILE, {
  executablePath: CHROME,
  headless: process.env.HEADLESS === '1',
  viewport: { width: 1360, height: 900 },
  locale: 'zh-CN',
  ...(proxy ? { proxy: { server: proxy } } : {}),
  args: ['--disable-blink-features=AutomationControlled', '--no-first-run', '--no-default-browser-check'],
});
const page = ctx.pages()[0] || await ctx.newPage();
await page.goto('https://dashboard.render.com/login', { waitUntil: 'domcontentloaded', timeout: 90000 });
await page.waitForTimeout(4000);
console.log('URL:', page.url());
console.log('TITLE:', await page.title());
await page.screenshot({ path: SHOT, fullPage: false });
const text = await page.evaluate(() => document.body.innerText);
console.log('TEXT:', text.slice(0, 1500));
const html = await page.content();
fs.writeFileSync('E:/tmp/tmall-genie-llm-gateway/.runtime/render-login.html', html);
const inputs = await page.evaluate(() =>
  [...document.querySelectorAll('input,button,a')].map(e => ({
    tag: e.tagName, type: e.type || '', name: e.name || '', id: e.id || '',
    text: (e.innerText || e.placeholder || e.value || '').trim().slice(0, 40),
    href: e.href || '',
  }))
);
console.log('ELEMENTS:', JSON.stringify(inputs.slice(0, 40)));
await ctx.close();
