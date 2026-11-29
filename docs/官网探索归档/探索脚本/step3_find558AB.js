async page => {
  const sleep = ms => page.waitForTimeout(ms);
  // 1. back to search tab
  let c = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const tab = Array.from(document.querySelectorAll('[role="tab"]')).filter(vis).find(t => t.textContent.includes('查找'));
    if (!tab) return null;
    const r = tab.getBoundingClientRect();
    return { x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2) };
  });
  if (!c) return 'search tab not found';
  await page.mouse.click(c.x, c.y); await sleep(4000);
  // 2. uncheck 已创建 (if checked)
  await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const cb = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis).find(x => {
      const p = x.closest('td,div,span');
      return p && p.textContent.includes('已创建');
    });
    if (cb && cb.checked) { cb.click(); }
  });
  await sleep(2000);
  // 3. fill part number field with 558AB
  c = await page.evaluate(() => {
    const i = Array.from(document.querySelectorAll('input')).find(x => x.id.endsWith('itPartNum::content'));
    if (!i) return null;
    const r = i.getBoundingClientRect();
    return { x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2) };
  });
  if (!c) return 'partnum input not found';
  await page.mouse.click(c.x, c.y); await sleep(500);
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('558AB'); await sleep(400);
  await page.keyboard.press('Tab'); await sleep(1500);
  // 4. click 查找
  c = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const el = Array.from(document.querySelectorAll('[role=button]')).filter(vis).find(e => e.textContent.replace(/\s+/g,' ').trim().startsWith('查找'));
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2) };
  });
  await page.mouse.click(c.x, c.y); await sleep(8000);
  // 5. dismiss possible dialog
  await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const ok = Array.from(document.querySelectorAll('[role=button], button')).filter(vis).find(e => /^(OK|确定)$/i.test(e.textContent.trim()));
    if (ok) ok.click();
  });
  await sleep(1500);
  // 6. read rows
  const rows = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis);
    const grid = grids.find(g => g.querySelectorAll('[role="row"]').length > 5);
    if (!grid) return null;
    const rows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2);
    return rows.slice(0, 10).map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 7).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 40)));
  });
  return JSON.stringify({ rows });
}
