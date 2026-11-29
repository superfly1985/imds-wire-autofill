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
  const candidates = ['company', 'user', 'mdsAdmin', 'mdsAdminSearch', 'statistics', 'orgUnitReport', 'personalSettings', 'userSearch', 'companyData'];
  const out = {};
  for (const c of candidates) {
    try {
      await page.goto('https://www.mdsystem.com/imdsnt/faces/' + c, { timeout: 20000 });
      await sleep(3500);
      const s = await summarize();
      const meaningful = s.headings.length > 0 || s.tabs.length > 0;
      const isError = await page.evaluate(() => document.body.innerText.includes('HTTP') || document.body.innerText.includes('Error') || document.body.innerText.includes('错误'));
      out[c] = meaningful && !isError ? s : { note: 'no page', headings: s.headings };
    } catch (e) { out[c] = { error: String(e).slice(0, 80) }; }
  }
  return JSON.stringify(out);
}
