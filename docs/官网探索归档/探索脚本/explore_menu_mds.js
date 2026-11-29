async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function itemsWithDepth() {
    return await page.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const clean = s => (s || '').replace(/\s+/g, ' ').trim();
      return Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis).map(el => {
        let depth = 0;
        let p = el.closest('ul');
        while (p) { depth++; p = p.parentElement ? p.parentElement.closest('ul') : null; }
        return { t: clean(el.textContent), d: depth };
      });
    });
  }
  async function openMenu(name) {
    await page.keyboard.press('Escape');
    await sleep(600);
    await page.getByRole('link', { name: name, exact: true }).click();
    await sleep(1800);
  }
  async function hoverItem(text) {
    const loc = page.locator('[role="menuitem"]').filter({ hasText: text }).first();
    await loc.hover();
    await sleep(1600);
  }
  const MENU = 'MDS';
  const result = { menu: MENU, captures: [] };
  await openMenu(MENU);
  const top = await itemsWithDepth();
  result.captures.push({ after: 'open', items: top });
  const topTexts = top.filter(x => x.d === 1).map(x => x.t);
  for (const t of topTexts) {
    await hoverItem(t);
    const items = await itemsWithDepth();
    result.captures.push({ after: 'hover: ' + t, items: items });
  }
  return JSON.stringify(result);
}
