async page => {
  const sleep = ms => page.waitForTimeout(ms);
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  if (!frame) return 'no frame';
  async function searchId(num) {
    const set = await frame.evaluate((num) => {
      const i = document.querySelector('input[id$="itModuleId::content"]');
      if (!i) return 'no input';
      i.focus();
      i.value = num;
      i.dispatchEvent(new Event('input', { bubbles: true }));
      i.dispatchEvent(new Event('change', { bubbles: true }));
      i.blur();
      return i.value;
    }, num);
    await sleep(2000);
    const v = await frame.evaluate(() => { const i = document.querySelector('input[id$="itModuleId::content"]'); return i ? i.value : null; });
    if (v !== num) return { fail: 'value not set', v };
    const btn = await frame.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const el = Array.from(document.querySelectorAll('[role=button], button, a')).filter(vis).find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith('查找'));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
    });
    if (!btn) return { fail: 'no btn' };
    await page.mouse.click(btn.x, btn.y);
    await sleep(9000);
    const res = await frame.evaluate(() => {
      const total = (document.body.textContent.match(/找到的记录总和\s*(\d+)/) || [])[1];
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis);
      const grid = grids.find(g => g.textContent.includes('ID / 版本'));
      let rows = null;
      if (grid && total !== '0') {
        const dataRows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2);
        rows = dataRows.slice(0, 5).map(tr => Array.from(tr.querySelectorAll('[role="rowheader"], [role="gridcell"]')).slice(0, 6).map(td => td.textContent.replace(/\s+/g, ' ').trim().slice(0, 40)));
      }
      return { total, rows };
    });
    return res;
  }
  const r1 = await searchId('73308220');
  if (r1 && r1.total === '0') {
    const r2 = await searchId('373308220');
    return JSON.stringify({ first73308220: r1, second373308220: r2 });
  }
  return JSON.stringify({ first73308220: r1 });
}
