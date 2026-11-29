async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function capture(menuName) {
    await page.keyboard.press('Escape');
    await sleep(600);
    await page.getByRole('link', { name: menuName, exact: true }).click();
    await sleep(1800);
    return await page.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const clean = s => (s || '').replace(/\s+/g, ' ').trim();
      return Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis).map(el => clean(el.textContent));
    });
  }
  const out = {};
  out.Functions = await capture('Functions');
  out.Administration = await capture('Administration');
  out.Help = await capture('Help');
  return JSON.stringify(out);
}
