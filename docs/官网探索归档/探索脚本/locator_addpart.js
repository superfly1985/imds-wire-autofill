async page => {
  const T = {};
  const t = (k) => { T[k] = Date.now(); };
  const sleep = ms => page.waitForTimeout(ms);
  const log = {};
  const main = page.locator('[role="treeitem"]');
  const fl = page.frameLocator('iframe[src*="lookupDatasheet"]');

  // 1. 双击模块根节点
  t('s0');
  await main.first().dblclick({ force: true, timeout: 8000 });
  await sleep(1500);
  t('s0_done');

  // 2. 点添加组件，等 iframe
  t('s1');
  await page.locator('img[alt="添加组件"]').click({ force: true, timeout: 8000 });
  const w1 = await page.waitForSelector('iframe[src*="lookupDatasheet"]', { state: 'visible', timeout: 20000 }).then(() => true).catch(() => false);
  if (!w1) return 'iframe timeout';
  t('s1_done');

  // 3. 勾选复选框（JS click，仅未勾选时）
  t('s2');
  const frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
  const cb = await frame.evaluate(() => {
    const c1 = document.querySelector('input[id$="sbcAcceptedMDSs::content"]');
    const c2 = document.querySelector('input[id$="sbcPublishedMDSs::content"]');
    if (!c1.checked) c1.click();
    if (!c2.checked) c2.click();
    return { c1: c1.checked, c2: c2.checked };
  });
  log.cb = cb;
  await sleep(2500);
  t('s2_done');

  // 4. 定位器点击 ID 输入框 → 键入
  t('s3');
  const idInput = fl.locator('input[id$="itModuleId::content"]');
  await idInput.click({ force: true, timeout: 10000 });
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('400074674'); await sleep(400);
  await page.keyboard.press('Tab');
  const w3 = await pollVal(fl, '400074674', 8000);
  if (!w3) return 'id commit timeout';
  t('s3_done');

  // 5. 点查找 → 等结果行出现目标ID
  t('s4');
  await fl.locator('[role=button], button, a').filter({ hasText: /^查找/ }).first().click({ force: true, timeout: 10000 });
  const w4 = await fl.locator('[role="row"]', { hasText: '400074674' }).first().waitFor({ state: 'visible', timeout: 25000 }).then(() => true).catch(() => false);
  if (!w4) return 'search result timeout';
  t('s4_done');

  // 6. 双击结果行 → 等树节点增加
  t('s5');
  const before = await main.count();
  await fl.locator('[role="row"]', { hasText: '400074674' }).first().dblclick({ force: true, timeout: 10000 });
  const w5 = await pollTree(page, before, 15000);
  if (!w5) return 'tree add timeout';
  t('s5_done');

  // 7. 选中新节点（0ˣ 开头或最后一个），填数量
  t('s6');
  const newNode = main.filter({ hasText: /0ˣ/ }).first();
  const isNew = await newNode.count();
  if (isNew > 0) { await newNode.click({ force: true }); } else { await main.last().click({ force: true }); }
  const qtyInput = page.locator('input[id*="insQuantity"]');
  await qtyInput.waitFor({ state: 'visible', timeout: 10000 });
  await qtyInput.click({ force: true });
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('1'); await sleep(300);
  await page.keyboard.press('Tab');
  const w6 = await poll(async () => {
    return await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return Array.from(tr.querySelectorAll('[role="treeitem"]')).some(i => i.textContent.trim().startsWith('1ˣ') && i.textContent.includes('MCON') === false && true); });
  }, 8000, 300);
  t('s6_done');

  // 8. 保存
  t('s7');
  await page.locator('img[alt="保存"]').click({ force: true, timeout: 8000 });
  const w7 = await poll(async () => {
    return await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存'); const btn = img.closest('a, [role=button]'); return btn.getAttribute('aria-disabled') === 'true' || btn.className.includes('disabled'); });
  }, 25000, 400);
  if (!w7) return 'save timeout';
  t('s7_done');

  const keys = Object.keys(T);
  const deltas = {};
  for (let i = 1; i < keys.length; i++) deltas[keys[i - 1] + '->' + keys[i]] = T[keys[i]] - T[keys[i - 1]];
  deltas.TOTAL = T.s7_done - T.s0;
  log.tree = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return Array.from(tr.querySelectorAll('[role="treeitem"]')).map(ti => ti.textContent.replace(/\s+/g, ' ').trim().slice(0, 40)); });
  log.timings = deltas;
  return JSON.stringify(log);

  async function pollVal(frameLoc, val, timeout) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const v = await frameLoc.locator('input[id$="itModuleId::content"]').inputValue().catch(() => null);
      if (v === val) return true;
      await sleep(300);
    }
    return false;
  }
  async function pollTree(pg, before, timeout) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const n = await pg.locator('[role="treeitem"]').count();
      if (n > before) return true;
      await sleep(300);
    }
    return false;
  }
}
