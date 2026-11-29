async page => {
  const T = {};
  const t = (k) => { T[k] = Date.now(); };
  const sleep = ms => page.waitForTimeout(ms);
  async function poll(descFn, timeoutMs, interval) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      if (await descFn()) return Date.now() - start;
      await sleep(interval || 300);
    }
    return -1;
  }
  const ts = () => new Date().toISOString().slice(14, 22);

  // 步骤0: 双击模块根节点（确保新零件挂在模块下）
  t('s0_start');
  let c = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; const el = Array.from(tr.querySelectorAll('[role="treeitem"]'))[0]; const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.dblclick(c.x, c.y);
  const w0 = await poll(async () => true, 2000, 500);
  t('s0_done');

  // 步骤1: 点添加组件 → 等 iframe 出现
  t('s1_click');
  c = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '添加组件'); const btn = img.closest('a, [role=button]'); const r = btn.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(c.x, c.y);
  const w1 = await poll(async () => {
    return await page.evaluate(() => { const f = Array.from(document.querySelectorAll('iframe')).find(x => x.src && x.src.includes('lookupDatasheet')); return !!(f && f.getBoundingClientRect().height > 50); });
  }, 20000, 250);
  if (w1 < 0) return 'iframe timeout';
  t('s1_iframe_ready');
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  const off = await page.evaluate(() => { const f = Array.from(document.querySelectorAll('iframe')).find(x => x.src && x.src.includes('lookupDatasheet')); const r = f.getBoundingClientRect(); return { left: r.left, top: r.top }; });

  // 步骤2: 勾选复选框（JS click，仅未勾选时）
  t('s2_cb');
  const cbState = await frame.evaluate(() => {
    const c1 = document.querySelector('input[id$="sbcAcceptedMDSs::content"]');
    const c2 = document.querySelector('input[id$="sbcPublishedMDSs::content"]');
    const before = { c1: c1.checked, c2: c2.checked };
    if (!c1.checked) c1.click();
    if (!c2.checked) c2.click();
    return before;
  });
  await sleep(2500);
  t('s2_done');

  // 步骤3: 填 ID（真实键入）
  t('s3_type');
  c = await frame.evaluate(() => { const i = document.querySelector('input[id$="itModuleId::content"]'); const r = i.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(off.left + c.x, off.top + c.y); await sleep(400);
  await page.keyboard.press('Control+a'); await sleep(150);
  await page.keyboard.type('554060288'); await sleep(400);
  await page.keyboard.press('Tab');
  const w3 = await poll(async () => { return await frame.evaluate(() => document.querySelector('input[id$="itModuleId::content"]').value === '554060288'); }, 6000, 250);
  if (w3 < 0) return 'id commit timeout';
  t('s3_committed');

  // 步骤4: 点查找 → 轮询等结果
  t('s4_search');
  c = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const el = Array.from(document.querySelectorAll('[role=button], button, a')).filter(vis).find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith('查找')); const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(off.left + c.x, off.top + c.y);
  const w4 = await poll(async () => {
    return await frame.evaluate(() => { const m = document.body.textContent.match(/找到的记录总和\s*(\d+)/); return m && parseInt(m[1]) > 0; });
  }, 20000, 300);
  if (w4 < 0) return 'search timeout';
  t('s4_results');

  // 步骤5: 双击结果行 → 等树节点增加
  const beforeCount = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return tr.querySelectorAll('[role="treeitem"]').length; });
  t('s5_dblclick');
  c = await frame.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const grids = Array.from(document.querySelectorAll('[role="grid"]')).filter(vis); const grid = grids.find(g => g.textContent.includes('554060288')); const rows = Array.from(grid.querySelectorAll('[role="row"]')).filter(r2 => r2.querySelectorAll('[role="gridcell"]').length > 2); const r = rows[0].getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.dblclick(off.left + c.x, off.top + c.y);
  const w5 = await poll(async () => {
    return await page.evaluate((n) => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return tr.querySelectorAll('[role="treeitem"]').length > n; }, beforeCount);
  }, 15000, 300);
  if (w5 < 0) return 'tree add timeout';
  t('s5_in_tree');

  // 步骤6: 选中节点 → 填数量 3
  t('s6_qty');
  c = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; const el = Array.from(tr.querySelectorAll('[role="treeitem"]')).find(i => i.textContent.includes('ASM') || i.textContent.includes('554060288') || i.textContent.startsWith('0ˣ')); const r = el.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(c.x, c.y);
  const w6a = await poll(async () => {
    return await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); return Array.from(document.querySelectorAll('input[type=text]')).filter(vis).some(i => i.id.includes('insQuantity')); });
  }, 10000, 250);
  c = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const i = Array.from(document.querySelectorAll('input[type=text]')).filter(vis).find(i2 => i2.id.includes('insQuantity')); const r = i.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(c.x, c.y); await sleep(300);
  await page.keyboard.press('Control+a'); await sleep(150);
  await page.keyboard.type('3'); await sleep(300);
  await page.keyboard.press('Tab');
  const w6 = await poll(async () => {
    return await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; const el = Array.from(tr.querySelectorAll('[role="treeitem"]')).find(i => i.textContent.trim().startsWith('3ˣ')); return !!el; });
  }, 8000, 300);
  if (w6 < 0) return 'qty timeout';
  t('s6_done');

  // 步骤7: 保存
  t('s7_save');
  c = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存'); const btn = img.closest('a, [role=button]'); const r = btn.getBoundingClientRect(); return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }; });
  await page.mouse.click(c.x, c.y);
  const w7 = await poll(async () => {
    return await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存'); const btn = img.closest('a, [role=button]'); return btn.getAttribute('aria-disabled') === 'true' || btn.className.includes('disabled'); });
  }, 20000, 400);
  if (w7 < 0) return 'save timeout';
  t('s7_saved');

  const keys = Object.keys(T);
  const deltas = {};
  for (let i = 1; i < keys.length; i++) deltas[keys[i - 1] + '->' + keys[i]] = T[keys[i]] - T[keys[i - 1]];
  deltas.TOTAL = T.s7_saved - T.s0_start;
  return JSON.stringify({ deltas, cbBefore: cbState, waits: { w1_iframe: w1, w3_commit: w3, w4_search: w4, w5_tree: w5, w6_qty: w6, w7_save: w7 } });
}
