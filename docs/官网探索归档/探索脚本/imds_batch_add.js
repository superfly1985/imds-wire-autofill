async page => {
  // ================= 参数区（每次运行改这里）=================
  const PARTS = [
    { imds: '1430705332', qty: '0.003', ident: '1054932', name: '胶带 N 107 074 01' },
    { imds: '888390606', qty: '1', ident: '31293', name: '连接器 1K0 972 704 C' }
  ];
  // ==========================================================
  const T0 = Date.now();
  const sleep = ms => page.waitForTimeout(ms);
  const results = [];
  const treeItems = page.locator('[role="treeitem"]');
  const addBtn = page.locator('img[id$="ctbAddComponent::icon"]');
  const fl = page.frameLocator('iframe[src*="lookupDatasheet"]');

  async function detectState() {
    return await page.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const tabs = Array.from(document.querySelectorAll('[role="tab"]')).filter(vis);
      const chengfen = tabs.find(t => t.textContent.includes('成分') || t.textContent.includes('Ingredients'));
      const tree = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0];
      const items = tree ? Array.from(tree.querySelectorAll('[role="treeitem"]')).map(ti => ti.textContent.replace(/\s+/g, ' ').trim()) : [];
      const addImg = Array.from(document.querySelectorAll('img')).filter(vis).find(i => (i.id || '').includes('ctbAddComponent'));
      const saveImg = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存');
      return {
        onImds: location.href.includes('mdsystem.com/imdsnt'),
        chengfenTab: chengfen ? { selected: chengfen.getAttribute('aria-selected') === 'true', disabled: chengfen.getAttribute('aria-disabled') === 'true' } : null,
        treeVisible: !!tree,
        moduleName: items[0] ? items[0].slice(0, 40) : null,
        treeCount: items.length,
        addBtnSrc: addImg ? (addImg.getAttribute('src') || '').split('/').pop() : null,
        unsaved: saveImg ? !((saveImg.closest('a, [role=button]').getAttribute('aria-disabled') === 'true') || saveImg.closest('a, [role=button]').className.includes('disabled')) : null
      };
    });
  }

  async function poll(fn, timeout, interval) {
    const start = Date.now();
    while (Date.now() - start < timeout) { if (await fn()) return true; await sleep(interval || 300); }
    return false;
  }
  const getFrame = async () => {
    const start = Date.now();
    while (Date.now() - start < 10000) { const f = page.frames().find(f => f.url().includes('lookupDatasheet')); if (f) return f; await sleep(300); }
    return null;
  };

  // ========== 初始状态判断 ==========
  let st = await detectState();
  if (!st.onImds) return JSON.stringify({ abort: 'not on IMDS app page', state: st });
  if (!st.treeVisible) {
    // 尝试点成分 Tab
    const tab = page.locator('[role="tab"]', { hasText: /成分|Ingredients/ }).first();
    await tab.click({ force: true, timeout: 8000 }).catch(() => {});
    await sleep(3000);
    st = await detectState();
    if (!st.treeVisible) return JSON.stringify({ abort: 'tree not visible, 成分 tab did not restore it', state: st });
  }
  const initialState = st;

  // ========== 单零件流程 ==========
  async function addOne(p, attempt) {
    const t0 = Date.now();
    // 0. 单击模块根 + 等添加按钮启用
    await treeItems.first().click({ force: true, timeout: 8000 });
    const w0 = await poll(async () => (await addBtn.getAttribute('src').catch(() => '')) === 'btn_add_component.png' || (await addBtn.getAttribute('src').catch(() => '')).endsWith('btn_add_component.png'), 15000, 300);
    if (!w0) return { ok: false, err: 'add button not enabled', ms: Date.now() - t0 };
    // 1. 开弹窗
    await addBtn.click({ force: true, timeout: 10000 });
    const w1 = await page.waitForSelector('iframe[src*="lookupDatasheet"]', { state: 'attached', timeout: 20000 }).then(() => true).catch(() => false);
    if (!w1) return { ok: false, err: 'iframe timeout', ms: Date.now() - t0 };
    let frame = await getFrame();
    if (!frame) return { ok: false, err: 'frame not registered', ms: Date.now() - t0 };
    // 2. 等表单 + 勾选（条件等待）
    const wForm = await poll(async () => {
      const ok = await frame.evaluate(() => !!document.querySelector('input[id$="sbcAcceptedMDSs::content"]')).catch(() => false);
      if (!ok) frame = page.frames().find(f => f.url().includes('lookupDatasheet'));
      return ok;
    }, 15000, 300);
    if (!wForm) return { ok: false, err: 'form not loaded', ms: Date.now() - t0 };
    await frame.evaluate(() => {
      const c1 = document.querySelector('input[id$="sbcAcceptedMDSs::content"]');
      const c2 = document.querySelector('input[id$="sbcPublishedMDSs::content"]');
      if (!c1.checked) c1.click();
      if (!c2.checked) c2.click();
    });
    const w2 = await poll(async () => await frame.evaluate(() => {
      const c1 = document.querySelector('input[id$="sbcAcceptedMDSs::content"]');
      const c2 = document.querySelector('input[id$="sbcPublishedMDSs::content"]');
      return c1 && c2 && c1.checked && c2.checked;
    }).catch(() => false), 8000, 300);
    if (!w2) return { ok: false, err: 'checkbox commit timeout', ms: Date.now() - t0 };
    // 3. 填 ID
    const idInput = fl.locator('input[id$="itModuleId::content"]');
    await idInput.click({ force: true, timeout: 10000 });
    await page.keyboard.press('Control+a'); await sleep(200);
    await page.keyboard.type(p.imds); await sleep(300);
    await page.keyboard.press('Tab');
    const w3 = await poll(async () => (await idInput.inputValue().catch(() => null)) === p.imds, 8000, 250);
    if (!w3) return { ok: false, err: 'id commit timeout', ms: Date.now() - t0 };
    // 4. 查找 + Ident 校验
    await fl.locator('[role=button], button, a').filter({ hasText: /^查找/ }).first().click({ force: true, timeout: 10000 });
    const row = fl.locator('[role="row"]', { hasText: p.imds }).first();
    const w4 = await row.waitFor({ state: 'visible', timeout: 25000 }).then(() => true).catch(() => false);
    if (!w4) return { ok: false, err: 'no result for ' + p.imds, ms: Date.now() - t0 };
    const rowText = await row.textContent();
    const identMatch = rowText.replace(/\s+/g, '').includes(p.ident);
    // 注：结果行"零件/条目号"是供应商自登记号，非我方Ident，仅作信息记录不作拦截
    // 5. 双击入树
    const before = await treeItems.count();
    await row.dblclick({ force: true, timeout: 10000 });
    const w5 = await poll(async () => (await treeItems.count()) > before, 15000, 300);
    if (!w5) return { ok: false, err: 'tree add timeout', ms: Date.now() - t0 };
    // 6. 填数量
    const newNode = treeItems.filter({ hasText: /0ˣ/ }).first();
    if (await newNode.count() > 0) await newNode.click({ force: true }); else await treeItems.last().click({ force: true });
    const qtyInput = page.locator('input[id*="insQuantity"]');
    await qtyInput.waitFor({ state: 'visible', timeout: 10000 });
    await qtyInput.click({ force: true });
    await page.keyboard.press('Control+a'); await sleep(150);
    await page.keyboard.type(p.qty); await sleep(250);
    await page.keyboard.press('Tab');
    const wantPrefix = p.qty + 'ˣ';
    const w6 = await poll(async () => await page.evaluate((pre) => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const tr = Array.from(document.querySelectorAll('[role="tree"]')).filter(vis)[0]; return tr && Array.from(tr.querySelectorAll('[role="treeitem"]')).some(i => i.textContent.replace(/\s+/g, ' ').trim().startsWith(pre)); }, wantPrefix), 10000, 300);
    if (!w6) return { ok: false, err: 'qty set timeout (tree not showing ' + wantPrefix + ')', ms: Date.now() - t0 };
    // 7. 保存 + 验证
    await page.locator('img[alt="保存"]').first().click({ force: true, timeout: 8000 });
    const w7 = await poll(async () => await page.evaluate(() => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const img = Array.from(document.querySelectorAll('img')).filter(vis).find(i => i.alt === '保存');
      if (!img) return false;
      const btn = img.closest('a, [role=button]');
      return btn.getAttribute('aria-disabled') === 'true' || btn.className.includes('disabled');
    }), 25000, 400);
    if (!w7) return { ok: false, err: 'save timeout', ms: Date.now() - t0 };
    return { ok: true, identMatch: identMatch, ms: Date.now() - t0 };
  }

  // ========== 批量循环 ==========
  for (const p of PARTS) {
    let r = null;
    try { r = await addOne(p, 1); }
    catch (e) { r = { ok: false, err: String(e).slice(0, 120), ms: 0 }; }
    if (!r.ok) {
      // 重试一次（先回稳定态）
      try {
        st = await detectState();
        if (st.treeVisible) { r = await addOne(p, 2); r.retried = true; }
      } catch (e2) { r = { ok: false, err: String(e2).slice(0, 120), retried: true, ms: 0 }; }
    }
    results.push({ part: p.name, imds: p.imds, qty: p.qty, ...r });
  }

  const finalState = await detectState();
  return JSON.stringify({
    initialState,
    results,
    success: results.filter(r => r.ok).length,
    failed: results.filter(r => !r.ok).length,
    totalTimeSec: Math.round((Date.now() - T0) / 1000),
    finalTreeCount: finalState.treeCount
  });
}
