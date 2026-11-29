async page => {
  const sleep = ms => page.waitForTimeout(ms);
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  if (!frame) return 'no lookup frame';
  async function getState() {
    return await frame.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const cb = (txt) => {
        const cbs = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis);
        const found = cbs.find(c => {
          let p = c.parentElement;
          for (let i = 0; i < 6 && p; i++) {
            if (p.textContent.replace(/\s+/g, ' ').includes(txt)) return true;
            p = p.parentElement;
          }
          return false;
        });
        return found ? { el: found, checked: found.checked } : null;
      };
      const idInput = Array.from(document.querySelectorAll('input')).filter(vis).find(i => i.id.endsWith('itModuleId::content'));
      return {
        cb1: cb('已接受的MDS'), cb2: cb('已发布的MDS'),
        idVal: idInput ? idInput.value : null,
        idRect: idInput ? (() => { const r = idInput.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; })() : null,
        total: (document.body.textContent.match(/找到的记录总和\s*(\d+)/) || [])[1] || '?'
      };
    });
  }
  async function clickRect(r) { await page.mouse.click(r.x, r.y); }
  const log = {};
  let s = await getState();
  if (!s.cb1 || !s.cb2) return 'checkboxes not found';
  if (!s.cb1.checked) { await clickRect(await (async () => { const st = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const cbs = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis); const found = cbs.find(c => { let p = c.parentElement; for (let i = 0; i < 6 && p; i++) { if (p.textContent.replace(/\s+/g, ' ').includes('已接受的MDS')) return true; p = p.parentElement; } return false; }); const r = found.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; }); return st; })()); await sleep(2500); }
  if (!(await getState()).cb1.checked) return 'cb1 check failed';
  log.cb1 = 'checked';
  if (!(await getState()).cb2.checked) {
    const st = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const cbs = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis); const found = cbs.find(c => { let p = c.parentElement; for (let i = 0; i < 6 && p; i++) { if (p.textContent.replace(/\s+/g, ' ').includes('已发布的MDS')) return true; p = p.parentElement; } return false; }); const r = found.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
    await clickRect(st); await sleep(2500);
  }
  if (!(await getState()).cb2.checked) return 'cb2 check failed';
  log.cb2 = 'checked';
  // fill ID (after all checkbox refreshes settled)
  s = await getState();
  if (!s.idRect) return 'id input gone';
  await clickRect(s.idRect); await sleep(500);
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('73308220'); await sleep(600);
  // verify value stuck (no Tab - avoid partial refresh clearing)
  let v = (await getState()).idVal;
  if (v !== '73308220') { await page.keyboard.press('Control+a'); await sleep(200); await page.keyboard.type('73308220'); await sleep(600); v = (await getState()).idVal; }
  log.idValue = v;
  // blur by clicking dialog header area (neutral)
  await page.mouse.click(500, 200); await sleep(1500);
  v = (await getState()).idVal;
  log.idAfterBlur = v;
  if (v !== '73308220') return JSON.stringify({ failed: 'id lost after blur', log });
  // click 查找 in frame
  const btn = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const el = Array.from(document.querySelectorAll('[role=button], button, a')).filter(vis).find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith('查找')); if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  if (!btn) return 'search btn not found';
  await clickRect(btn); await sleep(9000);
  const s2 = await getState();
  log.total = s2.total;
  const rows = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis); const grid = grids.find(g => g.textContent.includes('73308220')); if (!grid) return null; const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2); return dataRows.map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 6).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 40))); });
  log.rows = rows;
  return JSON.stringify(log);
}
