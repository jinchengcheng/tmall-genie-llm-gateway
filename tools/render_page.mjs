// 通用：带已保存的登录态打开某页面/点击某文字，输出 URL、正文、截图
import { chromium } from 'playwright-core';
import fs from 'node:fs';
const DIR = 'E:/tmp/tmall-genie-llm-gateway/.runtime';
const proxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '';
const action = process.argv[2] || 'open';
const arg = process.argv[3] || 'https://dashboard.render.com/';
const shotName = process.argv[4] || 'page';

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  proxy: proxy ? { server: proxy } : undefined,
  args: ['--ignore-certificate-errors', '--disable-blink-features=AutomationControlled'],
});
const state = JSON.parse(fs.readFileSync(DIR + '/render-state.json', 'utf8'));
const ctx = await browser.newContext({
  storageState: state, viewport: { width: 1360, height: 900 }, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
});
const page = await ctx.newPage();
await page.goto(arg, { waitUntil: 'commit', timeout: 45000 });
await page.waitForTimeout(5000);
if (action === 'click') {
  const target = process.argv[3];
  await page.getByText(target, { exact: false }).first().click({ timeout: 15000 }).catch(e => console.log('click err', String(e).slice(0, 150)));
  await page.waitForTimeout(5000);
} else if (action === 'clickurl') {
  // arg = url, argv[4] = text to click
  const t = process.argv[4];
  await page.getByText(t, { exact: false }).first().click({ timeout: 15000 }).catch(e => console.log('click err', String(e).slice(0, 150)));
  await page.waitForTimeout(5000);
}
console.log('URL:', page.url());
console.log('TITLE:', await page.title());
await page.screenshot({ path: `${DIR}/${shotName}.png` });
const text = await page.evaluate(() => document.body.innerText || '');
console.log('TEXT:\n' + text.replace(/\n{2,}/g, '\n').slice(0, 2500));
const inputs = await page.evaluate(() =>
  [...document.querySelectorAll('input,textarea,select,button,a')].map(e => ({
    tag: e.tagName, type: e.type || '', name: e.name || '', id: e.id || '',
    ph: (e.placeholder || '').slice(0, 40), text: (e.innerText || '').trim().slice(0, 40),
    href: (e.href || '').slice(0, 100),
  })).filter(e => e.tag !== 'A' || e.text)
);
fs.writeFileSync(`${DIR}/${shotName}.elements.json`, JSON.stringify(inputs, null, 1));
await ctx.storageState({ path: DIR + '/render-state.json' });
await browser.close();
