async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function coordByPrefix(prefix, tagSel) {
    return await page.evaluate(({ prefix, tagSel }) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const els = Array.from(document.querySelectorAll(tagSel)).filter(vis);
      const el = els.find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith(prefix));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + Math.min(r.width / 2, 80)), y: Math.round(r.top + r.height / 2) };
    }, { prefix, tagSel });
  }
  async function clickPrefix(prefix, tagSel) {
    const c = await coordByPrefix(prefix, tagSel);
    if (!c) throw new Error('not found: ' + prefix);
    await page.mouse.click(c.x, c.y);
  }
  await clickPrefix('MDS/组件单元', '[role="menuitem"]');
  await sleep(4500);
  // click Search button (查找)
  await clickPrefix('查找', 'button');
  await sleep(7000);
  // read first rows of result grid
  const rows = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const grids = Array.from(document.querySelectorAll('[role="grid"], table')).filter(vis);
    for (const grid of grids) {
      const trs = Array.from(grid.querySelectorAll('tr')).filter(tr => tr.querySelectorAll('td,th').length >= 5);
      const dataRows = trs.filter(tr => !tr.querySelector('th'));
      if (dataRows.length > 0) {
        return dataRows.slice(0, 5).map(tr => Array.from(tr.querySelectorAll('td')).slice(0, 8).map(td => td.textContent.replace(/\s+/g, ' ').trim()));
      }
    }
    return null;
  });
  return JSON.stringify({ url: location.href.split('?')[0], rows: rows });
}
