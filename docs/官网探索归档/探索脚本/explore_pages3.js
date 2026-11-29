async page => {
  const sleep = ms => page.waitForTimeout(ms);
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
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
  async function nav(path) {
    await page.keyboard.press('Escape');
    await sleep(800);
    try { await page.goto('https://www.mdsystem.com/imdsnt/faces/datasheetSearch'); await sleep(4000); } catch (e) {}
    await page.keyboard.press('Escape');
    await sleep(800);
    await page.getByRole('link', { name: path[0], exact: true }).click();
    await sleep(1500);
    for (let i = 1; i < path.length; i++) {
      const loc = page.getByRole('menuitem', { name: new RegExp('^' + esc(path[i])) }).first();
      if (i < path.length - 1) { await loc.hover(); await sleep(1500); }
      else { await loc.click(); await sleep(3500); }
    }
  }
  const out = {};
  const pages = [
    ['Administration', 'Company'],
    ['Administration', 'User'],
    ['Administration', 'MDS Admin'],
    ['Administration', 'MDS specific statistics'],
    ['Administration', 'Org Unit Report'],
    ['Administration', 'Personal Settings']
  ];
  for (const p of pages) {
    const key = p.join(' > ');
    try { await nav(p); out[key] = await summarize(); }
    catch (e) { out[key] = { error: String(e).slice(0, 120) }; }
  }
  return JSON.stringify(out);
}
