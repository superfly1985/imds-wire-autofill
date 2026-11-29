async page => {
  const sleep = ms => page.waitForTimeout(ms);
  async function summarize() {
    return await page.evaluate(() => {
      const clean = s => (s || '').replace(/\s+/g, ' ').trim();
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const res = { url: location.href.split('?')[0], headings: [], inputs: [], buttons: [], tabs: [], cols: [] };
      document.querySelectorAll('h1,h2').forEach(h => { if (vis(h)) res.headings.push(clean(h.textContent)); });
      document.querySelectorAll('input,textarea').forEach(i => {
        if (i.type === 'hidden' || !vis(i)) return;
        const label = clean(i.title || i.getAttribute('aria-label') || i.placeholder || i.id || i.type);
        res.inputs.push((i.type === 'checkbox' ? '[chk] ' : '') + label);
      });
      document.querySelectorAll('select').forEach(s => { if (vis(s)) res.inputs.push('[sel] ' + clean(s.title || s.id || '')); });
      document.querySelectorAll('button').forEach(b => {
        if (!vis(b)) return;
        const img = b.querySelector('img');
        const t = clean(b.title || b.textContent || (img ? img.alt : ''));
        if (t) res.buttons.push(t);
      });
      document.querySelectorAll('[role="tab"]').forEach(t => { if (vis(t)) res.tabs.push(clean(t.textContent)); });
      document.querySelectorAll('[role="columnheader"]').forEach(c => { if (vis(c)) res.cols.push(clean(c.textContent)); });
      return res;
    });
  }
  async function openAdminMenu() {
    await page.keyboard.press('Escape');
    await sleep(1000);
    const linkRect = await page.evaluate(() => {
      const links = Array.from(document.querySelectorAll('a')).filter(a => /^(Administration|管理)$/.test(a.textContent.trim()) && a.offsetParent);
      if (!links.length) return null;
      const r = links[0].getBoundingClientRect();
      return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
    });
    await page.mouse.click(linkRect.x, linkRect.y);
    await sleep(3500);
  }
  async function clickMenuItemExact(txt) {
    const rect = await page.evaluate((t) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const items = Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis);
      const el = items.find(e => e.textContent.replace(/\s+/g, ' ').trim() === t);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + Math.min(r.width / 2, 60)), y: Math.round(r.top + r.height / 2) };
    }, txt);
    if (!rect) throw new Error('not found: ' + txt);
    await page.mouse.move(rect.x, rect.y);
    await sleep(400);
    const rect2 = await page.evaluate((t) => {
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const items = Array.from(document.querySelectorAll('[role="menuitem"]')).filter(vis);
      const el = items.find(e => e.textContent.replace(/\s+/g, ' ').trim() === t);
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left + Math.min(r.width / 2, 60)), y: Math.round(r.top + r.height / 2) };
    }, txt);
    await page.mouse.click(rect2.x, rect2.y);
    await sleep(4500);
  }
  const out = {};
  for (const name of ['MDS Admin', 'Personal Settings']) {
    try {
      await openAdminMenu();
      await clickMenuItemExact(name);
      out[name] = await summarize();
    } catch (e) { out[name] = { error: String(e).slice(0, 150) }; }
  }
  return JSON.stringify(out);
}
