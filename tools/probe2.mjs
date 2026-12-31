import { chromium } from 'playwright-core';
const proxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '';
const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  proxy: proxy ? { server: proxy } : undefined,
  args: ['--ignore-certificate-errors', '--disable-blink-features=AutomationControlled'],
});
const page = await browser.newPage();
page.on('requestfailed', r => console.log('FAILED', r.url().slice(0, 80), r.failure()?.errorText));
page.on('response', r => { if (r.status() >= 300) console.log('RESP', r.status(), r.url().slice(0, 80)); });
for (const url of ['https://example.com', 'https://dashboard.render.com/login']) {
  try {
    const t0 = Date.now();
    await page.goto(url, { waitUntil: 'commit', timeout: 30000 });
    console.log('OK', url, 'in', Date.now() - t0, 'ms, title=', await page.title().catch(() => '?'));
    console.log('  url now:', page.url());
    console.log('  text:', (await page.evaluate(() => document.body?.innerText || '').catch(() => '')).slice(0, 200).replace(/\n/g, ' | '));
  } catch (e) { console.log('ERR', url, String(e).slice(0, 200)); }
}
await browser.close();
