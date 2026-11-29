# -*- coding: utf-8 -*-
"""IMDS 官网实时查询:两个零件号各搜一次,读结果网格的记录类型。
铁律:不 goto、只填零件号输入框+点查找按钮+读结果。搜索为页面内只读操作。
"""
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PART_INPUT = "pt1\\:dcSear\\:sfMdsLU\\:dcSearP\\:itPartNum\\:\\:content"

FIND_BTN_JS = """
() => {
  const pane = document.getElementById('pt1:dcSear');
  const scope = pane || document;
  const as = scope.querySelectorAll('a');
  for (const a of as) {
    if ((a.innerText || '').trim() === '查找' && a.getBoundingClientRect().width > 2) return true;
  }
  return false;
}
"""

RESULT_DUMP_JS = """
() => {
  const rows = [];
  document.querySelectorAll('table tr').forEach(tr => {
    const tds = Array.from(tr.querySelectorAll('td')).map(td => (td.innerText||'').trim().slice(0,24));
    if (tds.length >= 3 && tds.some(t => t)) rows.push(tds.slice(0, 8).join(' | '));
  });
  return rows.slice(0, 15);
}
"""

def find_and_dump(page, part_no):
    inp = page.locator("#" + PART_INPUT)
    inp.fill(part_no)
    inp.press("Tab")  # 触发 ADF 变更事件
    time.sleep(1)
    clicked = page.evaluate(FIND_BTN_JS)
    if not clicked:
        print("!! 查找按钮未定位到"); return
    page.evaluate("""
      () => {
        const pane = document.getElementById('pt1:dcSear');
        const as = (pane || document).querySelectorAll('a');
        for (const a of as) {
          if ((a.innerText || '').trim() === '查找' && a.getBoundingClientRect().width > 2) { a.click(); return true; }
        }
        return false;
      }
    """)
    time.sleep(5)  # 笔记:搜索网络往返 3-4s
    print(f"=== {part_no} 搜索结果 ===")
    for row in page.evaluate(RESULT_DUMP_JS):
        print("  ", row[:150])

def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        for no in sys.argv[1:] or ["30G970053J", "30G971558AB"]:
            find_and_dump(page, no)
        # 附带读当前 tab 激活状态
        print("=== Tab 状态 ===")
        for e in page.evaluate("""
          () => Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
            id: a.id.slice(0,40), text: (a.innerText||'').trim(),
            dis: a.className.includes('p_AFDisabled')
          }))
        """):
            print("  %(text)-10s disabled=%(dis)s  [%(id)s]" % e)
        browser.close()

main()
