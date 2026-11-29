async page => {
  const sleep = ms => page.waitForTimeout(ms);
  await page.getByRole('link', { name: '管理' }).click();
  await sleep(1500);
  await page.getByRole('menuitem', { name: '语言' }).first().hover();
  await sleep(1200);
  await page.getByRole('menuitem', { name: /^English/ }).first().click();
  await sleep(5000);
  const state = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    return Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis).map(el => clean(el.textContent)).slice(0, 6);
  });
  return JSON.stringify({ url: page.url().split('?')[0], topMenus: state });
}
