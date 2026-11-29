async page => {
  const sleep = ms => page.waitForTimeout(ms);
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  if (!frame) return 'lookup frame not found';
  async function coordInDialog(desc) {
    return await frame.evaluate((desc) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      if (desc.kind === 'checkbox') {
        const cbs = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis);
        const cb = cbs.find(c => {
          let p = c.parentElement;
          for (let i = 0; i < 6 && p; i++) {
            if (p.textContent.replace(/\s+/g, ' ').includes(desc.text)) return true;
            p = p.parentElement;
          }
          return false;
        });
        if (!cb) return null;
        const r = cb.getBoundingClientRect();
        return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2), checked: cb.checked };
      }
      if (desc.kind === 'textboxById') {
        const i = Array.from(document.querySelectorAll('input')).filter(vis).find(x => x.id.endsWith(desc.suf));
        if (!i) return null;
        const r = i.getBoundingClientRect();
        return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
      }
      if (desc.kind === 'imgAlt') {
        const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === desc.alt);
        if (!img) return null;
        const r = img.getBoundingClientRect();
        return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
      }
      return null;
    }, desc);
  }
  async function clickAt(c) { await page.mouse.click(c.x, c.y); }
  const log = {};
  let c = await coordInDialog({ kind: 'checkbox', text: '已接受的MDS' });
  if (!c) return 'cb1 not found';
  if (!c.checked) { await clickAt(c); await sleep(1500); }
  log.cb1 = 'done';
  c = await coordInDialog({ kind: 'checkbox', text: '已发布的MDS' });
  if (!c) return 'cb2 not found';
  if (!c.checked) { await clickAt(c); await sleep(1500); }
  log.cb2 = 'done';
  c = await coordInDialog({ kind: 'textboxById', suf: 'itModuleId::content' });
  if (!c) return 'id input not found';
  await clickAt(c); await sleep(500);
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('73308220'); await sleep(400);
  await page.keyboard.press('Tab'); await sleep(1200);
  log.id = 'filled';
  c = await coordInDialog({ kind: 'imgAlt', alt: '查找' });
  if (!c) return 'search btn not found';
  await clickAt(c); await sleep(8000);
  log.searched = true;
  const rows = await frame.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis);
    const grid = grids.find(g => g.textContent.includes('73308220'));
    if (!grid) return null;
    const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2);
    return dataRows.map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 6).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 35)));
  });
  log.rows = rows;
  return JSON.stringify(log);
}
