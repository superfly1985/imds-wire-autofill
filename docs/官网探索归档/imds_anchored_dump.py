# -*- coding: utf-8 -*-
"""关键词锚定:在页面里搜目标零件号出现的元素及所在行文本(只读)。"""
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PART_INPUT = "pt1\\:dcSear\\:sfMdsLU\\:dcSearP\\:itPartNum\\:\\:content"

def anchored_dump(page, keywords):
    return page.evaluate("""
      (kws) => {
        const out = [];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const hits = new Set();
        while (walker.nextNode()) {
          const t = walker.currentNode.textContent || '';
          if (kws.some(k => t.includes(k))) {
            let el = walker.currentNode.parentElement;
            // 上溯到行级容器(tr 或较大 div)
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
    """, keywords)

def main():
    kws = sys.argv[1:] or ["30G970053J", "30G971558AB", "30G971558AA", "30G971558P", "1541552250"]
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        print("URL:", page.url[:80])
        for line in anchored_dump(page, kws):
            print("HIT:", line[:200])
        # tab 状态
        for e in page.evaluate("""
          () => Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
            text: (a.innerText||'').trim(), dis: a.className.includes('p_AFDisabled')
          }))
        """):
            print("TAB %(text)-12s disabled=%(dis)s" % e)
        browser.close()

main()
