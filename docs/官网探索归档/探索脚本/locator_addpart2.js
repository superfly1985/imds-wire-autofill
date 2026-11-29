async page => {
  const T = {};
  const t = (k) => { T[k] = Date.now(); };
  const sleep = ms => page.waitForTimeout(ms);
  const log = {};
  const treeItems = page.locator('[role="treeitem"]');
  const fl = page.frameLocator('iframe[src*="lookupDatasheet"]');

  // 1. 双击模块根节点，等待树工具栏"添加组件"变为可用
  t('s0');
  await treeItems.first().dblclick({ force: true, timeout: 8000 });
  const enableWait = await page.locator('img[src$="btn_add_component.png"]').waitFor({ state: 'visible', timeout: 15000 }).then(() => true).catch(() => false);
  if (!enableWait) return 'add-component button still disabled (did not select module?)';
  t('s0_done');

  // 2. 点添加组件（只匹配启用版本），等 iframe
  t('s1');
  await page.locator('img[src$="btn_add_component.png"]').click({ force: true, timeout: 8000 });
  const w1 = await page.waitForSelector('iframe[src*="lookupDatasheet"]', { state: 'visible', timeout: 20000 }).then(() => true).catch(() => false);
  if (!w1) return 'iframe timeout';
  t('s1_done');

  // 3. 勾选复选框（JS click）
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
  const w3 = await (async () => { const start = Date.now(); while (Date.now() - start < 8000) { const v = await idInput.inputValue().catch(() => null); if (v === '400074674') return true; await sleep(300); } return false; })();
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
  const before = await treeItems.count();
  await fl.locator('[role="row"]', { hasText: '400074674' }).first().dblclick({ force: true, timeout: 10000 });
  const w5 = await (async () => { const start = Date.now(); while (Date.now() - start < 15000) { const n = await treeItems.count(); if (n > before) return true; await sleep(300); } return false; })();
  if (!w5) return 'tree add timeout';
  t('s5_done');

  // 7. 选中新节点（0ˣ 开头或最后一个），填数量
  t('s6');
  const newNode = treeItems.filter({ hasText: /0ˣ/ }).first();
  if (await newNode.count() > 0) { await newNode.click({ force: true }); } else { await treeItems.last().click({ force: true }); }
  const qtyInput = page.locator('input[id*="insQuantity"]');
  await qtyInput.waitFor({ state: 'visible', timeout: 10000 });
  await qtyInput.click({ force: true });
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('1'); await sleep(300);
  await page.keyboard.press('Tab');
  await sleep(2500);
  t('s6_done');

  // 8. 保存（树工具栏的保存按钮）
  t('s7');
  await page.locator('img[alt="保存"]').first().click({ force: true, timeout: 8000 });
  const w7 = await (async () => { const start = Date.now(); while (Date.now() - start < 25000) { const dis = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存'); const btn = img.closest('a, [role=button]'); return btn.getAttribute('aria-disabled') === 'true' || btn.className.includes('disabled'); }); if (dis) return true; await sleep(400); } return false; })();
  if (!w7) return 'save timeout';
  t('s7_done');

  const keys = Object.keys(T);
  const deltas = {};
  for (let i = 1; i < keys.length; i++) deltas[keys[i - 1] + '->' + keys[i]] = T[keys[i]] - T[keys[i - 1]];
  deltas.TOTAL = T.s7_done - T.s0;
  log.tree = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return Array.from(tr.querySelectorAll('[role="treeitem"]')).map(ti => ti.textContent.replace(/\s+/g, ' ').trim().slice(0, 45)); });
  log.timings = deltas;
  return JSON.stringify(log);
}
