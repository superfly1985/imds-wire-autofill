async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function coordOf(desc) {
    return await page.evaluate((desc) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      let el = null;
      if (desc.kind === 'checkboxText') {
        const items = Array.from(document.querySelectorAll('input[type=checkbox]')).filter(vis);
        el = items.find(c => {
          const lab = c.closest('td,div,span');
          return lab && lab.textContent.replace(/\s+/g, ' ').includes(desc.text);
        });
      } else if (desc.kind === 'dateInput') {
        const inputs = Array.from(document.querySelectorAll('input[type=text]')).filter(vis);
        el = inputs.find(i => (i.title || '').includes(desc.label) && (i.value || '').match(/\d{4}-\d{2}-\d{2}/) && !i.disabled && !i.readOnly);
      } else if (desc.kind === 'buttonPrefix') {
        const btns = Array.from(document.querySelectorAll('[role=button]')).filter(vis);
        el = btns.find(b => b.textContent.replace(/\s+/g, ' ').trim().startsWith(desc.text));
      }
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
    }, desc);
  }
  async function clickAt(c) { await page.mouse.click(c.x, c.y); }
  const steps = [];
  // 1. check 已创建 checkbox
  let c = await coordOf({ kind: 'checkboxText', text: '已创建' });
  if (!c) return 'checkbox not found';
  await clickAt(c); await sleep(2500);
  steps.push('checked');
  // 2. fill 从 date
  c = await coordOf({ kind: 'dateInput', label: '从' });
  if (!c) return 'from-date input not found';
  await clickAt(c); await sleep(600);
  await page.keyboard.press('Control+a'); await sleep(300);
  await page.keyboard.type('2026-01-01'); await sleep(400);
  await page.keyboard.press('Tab'); await sleep(1500);
  steps.push('date set');
  // 3. click 查找
  c = await coordOf({ kind: 'buttonPrefix', text: '查找' });
  if (!c) return 'search button not found';
  await clickAt(c); await sleep(8000);
  steps.push('searched');
  return JSON.stringify({ steps, url: page.url().split('?')[0] });
}
