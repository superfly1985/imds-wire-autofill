# -*- coding: utf-8 -*-
"""对比查询 30G970053J:搜索 -> 读命中行 -> 选中命中行 -> 读 Tab 激活状态。
铁律:不 goto、不清存储、不点提交类按钮;选中搜索结果行属只读操作。
"""
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PART_INPUT = "pt1\\:dcSear\\:sfMdsLU\\:dcSearP\\:itPartNum\\:\\:content"

ANCHORED_DUMP_JS = """
(kws) => {
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const hits = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode.textContent || '';
    if (kws.some(k => t.includes(k))) {
      let el = walker.currentNode.parentElement;
      let row = el;
      for (let i = 0; i < 8 && row; i++) {
        if (row.tagName === 'TR' || (row.className||'').toString().includes('af_table_data-row')) break;
        row = row.parentElement;
      }
      row = row || el;
      const key = row.innerText ? row.innerText.slice(0, 200) : '';
      if (!hits.has(key)) { hits.add(key); out.push(key.replace(/\\s+/g, ' ')); }
    }
  }
  return out.slice(0, 12);
}
"""

def tab_dump(page):
    return page.evaluate("""
      () => Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
        text: (a.innerText||'').trim(), dis: a.className.includes('p_AFDisabled')
      }))
    """)

def main():
    part = sys.argv[1] if len(sys.argv) > 1 else "30G970053J"
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        print("URL:", page.url[:90])

        inp = page.locator("#" + PART_INPUT)
        inp.fill(part)
        inp.press("Tab")
        time.sleep(1)
        ok = page.evaluate("""
          () => {
            const pane = document.getElementById('pt1:dcSear');
            const as = (pane || document).querySelectorAll('a');
            for (const a of as) {
              if ((a.innerText || '').trim() === '查找' && a.getBoundingClientRect().width > 2) { a.click(); return true; }
            }
            return false;
          }
        """)
        print("clicked_find:", ok)
        time.sleep(5)

        print(f"=== {part} 命中行 ===")
        for line in page.evaluate(ANCHORED_DUMP_JS, [part]):
            print("HIT:", line[:200])

        # 选中命中行:点命中行的第一个单元格(仅选中,只读)
        sel = page.evaluate("""
          (kw) => {
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            while (walker.nextNode()) {
              const t = walker.currentNode.textContent || '';
              if (t.includes(kw)) {
                let row = walker.currentNode.parentElement;
                for (let i = 0; i < 8 && row; i++) {
                  if (row.tagName === 'TR' || (row.className||'').toString().includes('af_table_data-row')) break;
                  row = row.parentElement;
                }
                if (row && row.tagName === 'TR') {
                  const td = row.querySelector('td') || row;
                  td.click();
                  return (row.innerText||'').replace(/\\s+/g,' ').slice(0,120);
                }
              }
            }
            return null;
          }
        """, part)
        print("selected_row:", sel)
        time.sleep(3)

        print(f"=== {part} Tab 状态(选中后) ===")
        for e in tab_dump(page):
            print("TAB %(text)-12s disabled=%(dis)s" % e)
        browser.close()

main()
