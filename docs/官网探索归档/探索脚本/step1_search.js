async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function coordByText(txt, tagSel) {
    return await page.evaluate(({ txt, tagSel }) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const els = Array.from(document.querySelectorAll(tagSel)).filter(vis);
      const el = els.find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith(txt));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2), text: el.textContent.replace(/\s+/g, ' ').trim().slice(0, 60) };
    }, { txt, tagSel });
  }
  async function clickCoord(c) { await page.mouse.click(c.x, c.y); }
  // 1. Navigate: Functions > MDS/Module Search
  await page.keyboard.press('Escape'); await sleep(800);
  let r = await page.evaluate(() => { const a = Array.from(document.querySelectorAll('a')).find(x => x.textContent.trim() === 'Functions' && x.offsetParent); const rc = a.getBoundingClientRect(); return { x: Math.round(rc.left + rc.width / 2), y: Math.round(rc.top + rc.height / 2) }; });
  await clickCoord(r); await sleep(2000);
  r = await coordByText('MDS/Module Search', '[role="menuitem"]');
  if (!r) return 'menu item not found';
  await clickCoord(r); await sleep(4000);
  // 2. Click Search button
  const btn = await coordByText('Search', 'button');
  if (btn) { await clickCoord(btn); await sleep(6000); }
  // 3. Snapshot result grid rows
  const rows = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const grid = Array.from(document.querySelectorAll('[role="grid"]')).find(vis);
    if (!grid) return null;
    const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2);
    return dataRows.slice(0, 3).map(row => {
      const cells = Array.from(row.querySelectorAll('[role="rowheader"],[role="gridcell"]')).map(c => c.textContent.replace(/\s+/g, ' ').trim());
      return cells.slice(0, 8);
    });
  });
  return JSON.stringify({ url: location.href.split('?')[0], firstRows: rows });
}
