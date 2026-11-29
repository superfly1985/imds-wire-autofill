async page => {
  const sleep = ms => page.waitForTimeout(ms);
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  if (!frame) return 'no frame';
  const log = {};
  async function idRect() {
    return await frame.evaluate(() => { const i = document.querySelector('input[id$="itModuleId::content"]'); if (!i) return null; const r = i.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  }
  async function readVal() {
    return await frame.evaluate(() => { const i = document.querySelector('input[id$="itModuleId::content"]'); return i ? i.value : null; });
  }
  // 方式A: 真实键入 + Tab
  let c = await idRect();
  await page.mouse.click(c.x, c.y); await sleep(500);
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('73308220'); await sleep(500);
  await page.keyboard.press('Tab'); await sleep(3000);
  log.afterTab = await readVal();
  if (log.afterTab !== '73308220') {
    // 方式B: 重新键入，失焦用点击弹窗标题区
    c = await idRect();
    await page.mouse.click(c.x, c.y); await sleep(500);
    await page.keyboard.press('Control+a'); await sleep(200);
    await page.keyboard.type('73308220'); await sleep(500);
    await page.mouse.click(600, 180); await sleep(3000);
    log.afterNeutralClick = await readVal();
  }
  if ((log.afterTab === '73308220') || (log.afterNeutralClick === '73308220')) {
    // 值保住了，点查找
    const btn = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const el = Array.from(document.querySelectorAll('[role=button], button, a')).filter(vis).find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith('查找')); if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
    await page.mouse.click(btn.x, btn.y); await sleep(9000);
    log.totalAfterSearch = await frame.evaluate(() => { const m = document.body.textContent.match(/找到的记录总和\s*(\d+)/); return m ? m[1] : '?'; });
    const rows = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis); const grid = grids.find(g => g.textContent.includes('ID / 版本')); if (!grid) return null; const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2); return dataRows.slice(0, 5).map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 6).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 40))); });
    log.rows = rows;
  }
  return JSON.stringify(log);
}
