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
  async function navItem(itemPattern) {
    await page.keyboard.press('Escape');
    await sleep(800);
    const menuLink = page.locator('[role="menuitem"] > a, [role="menuitem"] link').filter({ hasText: /^(管理|Administration)$/ }).first();
    const alt = page.getByRole('link', { name: /^(管理|Administration)$/ }).first();
    let target = null;
    try { await alt.click({ timeout: 8000 }); } catch (e) { await menuLink.click({ timeout: 8000, force: true }); }
    await sleep(1800);
    await page.getByRole('menuitem', { name: new RegExp(itemPattern) }).first().click();
    await sleep(3500);
  }
  const out = {};
  const pages = [
    ['Company', '^(企业|Company)$'],
    ['User', '^(用户|User)$'],
    ['MDS Admin', '^(管理MDS|MDS Admin)$'],
    ['MDS specific statistics', '^(MDS相关的统计|MDS specific statistics)$'],
    ['Org Unit Report', '^(组织单位报表|Org Unit Report)$'],
    ['Personal Settings', '^(个人设置|Personal Settings)$']
  ];
  for (const [name, pat] of pages) {
    try { await navItem(pat); out[name] = await summarize(); }
    catch (e) { out[name] = { error: String(e).slice(0, 150) }; }
  }
  return JSON.stringify(out);
}
