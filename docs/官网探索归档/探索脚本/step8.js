async page => {
  const sleep = ms => page.waitForTimeout(ms);
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  if (!frame) return 'no frame';
  // iframe 在页面中的偏移
  const off = await page.evaluate(() => {
    const f = Array.from(document.querySelectorAll('iframe')).find(x => x.src && x.src.includes('lookupDatasheet'));
    if (!f) return null;
    const r = f.getBoundingClientRect();
    return { left: r.left, top: r.top };
  });
  if (!off) return 'iframe el not found';
  const log = {};
  const toPage = (c) => ({ x: Math.round(off.left + c.x), y: Math.round(off.top + c.y) });
  // 1. 勾选复选框（JS click 无需坐标）
  await frame.evaluate(() => {
    const c1 = document.querySelector('input[id$="sbcAcceptedMDSs::content"]');
    const c2 = document.querySelector('input[id$="sbcPublishedMDSs::content"]');
    if (c1 && !c1.checked) c1.click();
    if (c2 && !c2.checked) c2.click();
  });
  await sleep(3500);
  log.cb = await frame.evaluate(() => ({ c1: document.querySelector('input[id$="sbcAcceptedMDSs::content"]').checked, c2: document.querySelector('input[id$="sbcPublishedMDSs::content"]').checked }));
  // 2. 坐标点击聚焦 ID 输入框（iframe 偏移修正）
  const c = await frame.evaluate(() => { const i = document.querySelector('input[id$="itModuleId::content"]'); const r = i.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  const pc = toPage(c);
  await page.mouse.click(pc.x, pc.y); await sleep(800);
  log.focused = await frame.evaluate(() => document.activeElement && document.activeElement.id.endsWith('itModuleId::content'));
  await page.keyboard.press('Control+a'); await sleep(300);
  await page.keyboard.type('73308220'); await sleep(600);
  log.beforeTab = await frame.evaluate(() => document.querySelector('input[id$="itModuleId::content"]').value);
  await page.keyboard.press('Tab'); await sleep(3000);
  log.afterTab = await frame.evaluate(() => document.querySelector('input[id$="itModuleId::content"]').value);
  if (log.afterTab !== '73308220') return JSON.stringify({ failed: 'id wrong', log });
  // 3. 点查找（同样修正偏移）
  const btn = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const el = Array.from(document.querySelectorAll('[role=button], button, a')).filter(vis).find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith('查找')); if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  const pb = toPage(btn);
  await page.mouse.click(pb.x, pb.y); await sleep(9000);
  // 4. 读结果
  log.result = await frame.evaluate(() => {
    const total = (document.body.textContent.match(/找到的记录总和\s*(\d+)/) || [])[1];
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis);
    const grid = grids.find(g => g.textContent.includes('ID / 版本'));
    let rows = null;
    if (grid && total !== '0') {
      const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2);
      rows = dataRows.slice(0, 5).map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 6).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 45)));
    }
    return { total, rows };
  });
  return JSON.stringify(log);
}
