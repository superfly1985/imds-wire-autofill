async page => {
  const T = {};
  const t = (k) => { T[k] = Date.now(); };
  const sleep = ms => page.waitForTimeout(ms);
  const log = {};
  const treeItems = page.locator('[role="treeitem"]');
  const fl = page.frameLocator('iframe[src*="lookupDatasheet"]');
  const getFrame = async () => { const start = Date.now(); while (Date.now() - start < 10000) { const f = page.frames().find(f => f.url().includes('lookupDatasheet')); if (f) return f; await sleep(300); } return null; };

  t('s1');
  await page.locator('img[src$="btn_add_component.png"]').first().click({ force: true, timeout: 8000 });
  const w1 = await page.waitForSelector('iframe[src*="lookupDatasheet"]', { state: 'attached', timeout: 20000 }).then(() => true).catch(() => false);
  if (!w1) return 'iframe timeout';
  const frame = await getFrame();
  if (!frame) return 'cdp frame not registered';
  t('s1_done');

  t('s2');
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

  t('s3');
  const idInput = fl.locator('input[id$="itModuleId::content"]');
  await idInput.click({ force: true, timeout: 10000 });
  await page.keyboard.press('Control+a'); await sleep(200);
  await page.keyboard.type('400074674'); await sleep(400);
  await page.keyboard.press('Tab');
  const w3 = await (async () => { const start = Date.now(); while (Date.now() - start < 8000) { const v = await idInput.inputValue().catch(() => null); if (v === '400074674') return true; await sleep(300); } return false; })();
  if (!w3) return 'id commit timeout';
  t('s3_done');

  t('s4');
  await fl.locator('[role=button], button, a').filter({ hasText: /^查找/ }).first().click({ force: true, timeout: 10000 });
  const w4 = await fl.locator('[role="row"]', { hasText: '400074674' }).first().waitFor({ state: 'visible', timeout: 25000 }).then(() => true).catch(() => false);
  if (!w4) return 'search result timeout';
  t('s4_done');

  t('s5');
  const before = await treeItems.count();
  await fl.locator('[role="row"]', { hasText: '400074674' }).first().dblclick({ force: true, timeout: 10000 });
  const w5 = await (async () => { const start = Date.now(); while (Date.now() - start < 15000) { const n = await treeItems.count(); if (n > before) return true; await sleep(300); } return false; })();
  if (!w5) return 'tree add timeout';
  t('s5_done');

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

  t('s7');
  await page.locator('img[alt="保存"]').first().click({ force: true, timeout: 8000 });
  const w7 = await (async () => { const start = Date.now(); while (Date.now() - start < 25000) { const dis = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存'); const btn = img.closest('a, [role=button]'); return btn.getAttribute('aria-disabled') === 'true' || btn.className.includes('disabled'); }); if (dis) return true; await sleep(400); } return false; })();
  if (!w7) return 'save timeout';
  t('s7_done');

  const keys = Object.keys(T);
  const deltas = {};
  for (let i = 1; i < keys.length; i++) deltas[keys[i - 1] + '->' + keys[i]] = T[keys[i]] - T[keys[i - 1]];
  deltas.TOTAL = T.s7_done - T.s1;
  log.tree = await page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return Array.from(tr.querySelectorAll('[role="treeitem"]')).map(ti => ti.textContent.replace(/\s+/g, ' ').trim().slice(0, 45)); });
  log.timings = deltas;
  return JSON.stringify(log);
}
