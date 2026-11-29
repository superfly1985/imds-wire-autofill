# -*- coding: utf-8 -*-
"""用页内 JS 批量枚举可点击元素(只读)。"""
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

JS = """
() => {
  const out = [];
  document.querySelectorAll('a, button, input[type=button], input[type=submit], [onclick]').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    const t = (el.innerText || el.value || el.title || '').trim().slice(0, 30);
    if (!t) return;
    out.push({tag: el.tagName, id: (el.id||'').slice(0,50), cls: (el.className||'').toString().slice(0,40), text: t});
  });
  return out.slice(0, 40);
}
"""

def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        for e in page.evaluate(JS):
            print("%(tag)-8s id=%(id)-50s cls=%(cls)-40s text=%(text)r" % e)
        browser.close()

main()
