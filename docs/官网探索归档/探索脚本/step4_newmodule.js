async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function coordByPrefix(prefix) {
    return await page.evaluate((prefix) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const els = Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis);
      const el = els.find(e => e.textContent.replace(/\s+/g, ' ').trim().startsWith(prefix));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + Math.min(r.width / 2, 80)), y: Math.round(r.top + r.height / 2) };
    }, prefix);
  }
  async function moveOrClick(prefix, click) {
    const c = await coordByPrefix(prefix);
    if (!c) throw new Error('not found: ' + prefix);
    await page.mouse.move(c.x, c.y);
    if (click) await page.mouse.click(c.x, c.y);
  }
  await page.keyboard.press('Escape'); await sleep(800);
  // open MDS menu
  await moveOrClick('MDS', true); await sleep(2000);
  // hover 新的 / New
  try { await moveOrClick('新的', false); } catch (e) { await moveOrClick('New', false); }
  await sleep(1800);
  // hover 组件单元 / Module
  try { await moveOrClick('组件单元', false); } catch (e) { await moveOrClick('Module', false); }
  await sleep(1800);
  // click 组件 / Component leaf
  try { await moveOrClick('组件Alt+Shift+4', true); } catch (e) { await moveOrClick('ComponentAlt+Shift+4', true); }
  await sleep(6000);
  // dump form fields
  const form = await page.evaluate(() => {
    const vis = el => !!(el.offsetParent || el.getClientRects().length);
    const inputs = Array.from(document.querySelectorAll('input,select,textarea')).filter(vis).filter(i => i.type !== 'hidden' && i.type !== 'checkbox');
    return {
      url: page.url ? undefined : undefined,
      fields: inputs.map(i => ({ tag: i.tagName, type: i.type || '', id: (i.id || '').slice(-40), title: i.title || '', val: (i.value || '').slice(0, 30) })),
      checkboxes: Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis).map(cb => ({ id: (cb.id || '').slice(-30), checked: cb.checked })),
      buttons: Array.from(document.querySelectorAll('[role=button]')).filter(vis).map(b => (b.textContent || '').replace(/\s+/g, ' ').trim() || (b.querySelector('img') ? b.querySelector('img').alt : '')).filter(Boolean).slice(0, 20)
    };
  });
  return JSON.stringify(form);
}
