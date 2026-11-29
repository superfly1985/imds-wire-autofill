# -*- coding: utf-8 -*-
"""在已打开的引用弹窗内完成：勾两框 -> 填ID -> 查找 -> 选行 -> 应用。iframe 按 src 定位，不写死 id。
用法：python do_reference.py 566990131
"""
import sys
import time
import json
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
IMDS = sys.argv[1] if len(sys.argv) > 1 else "566990131"


def get_frame(page):
    return next((f for f in page.frames if "lookupDatasheet" in (f.url or "")), None)


def iframe_offset(page):
    return page.evaluate("""
      () => { for (const f of document.querySelectorAll('iframe')) {
        if ((f.src||'').includes('lookupDatasheet')) { const b = f.getBoundingClientRect();
          return {x: b.x, y: b.y, w: Math.round(b.width), h: Math.round(b.height)}; } }
        return null; }
    """)


def fr_rect(fr, js):
    return fr.evaluate("""
      (js) => { const el = eval(js); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, js)


def find_btn(fr, text):
    return fr.evaluate("""
      (text) => { const out = [];
        document.querySelectorAll('a, td, button').forEach(el => {
          const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
          if (t === text && b.width > 18 && b.height > 8) out.push({x: b.x+b.width/2, y: b.y+b.height/2, s: b.width*b.height}); });
        out.sort((a,b) => a.s - b.s); return out[0] || null; }
    """, text)


with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp(CDP)
    ctx = browser.contexts[0]
    page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
    fr = get_frame(page)
    off = iframe_offset(page)
    print("frame:", (fr.url[:80] if fr else None), "| offset:", off)
    if not fr or not off:
        print("!! 没有引用弹窗"); browser.close(); raise SystemExit

    # 勾选两框
    for eid, label in [("sbcAcceptedMDSs", "已接受的MDS"), ("sbcPublishedMDSs", "已发布的MDS")]:
        js = f"""document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:{eid}::content')"""
        cur = fr.evaluate("(js) => { const el = eval(js); return el ? el.checked : null; }", js)
        if cur is False:
            r = fr_rect(fr, js)
            page.mouse.click(off["x"] + r["x"], off["y"] + r["y"]); time.sleep(1.4)
        print(f"  {label}: {fr.evaluate('(js) => { const el = eval(js); return el ? el.checked : null; }', js)}")

    # 填 ID
    js_id = "document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content')"
    r = fr_rect(fr, js_id)
    page.mouse.click(off["x"] + r["x"], off["y"] + r["y"])
    page.keyboard.press("Control+a")
    page.keyboard.type(IMDS, delay=40)
    page.keyboard.press("Tab"); time.sleep(1.5)
    print("  ID 值:", fr.evaluate("(js) => eval(js).value", js_id))

    # 查找
    b = find_btn(fr, "查找")
    if not b:
        print("!! 无查找按钮"); browser.close(); raise SystemExit
    page.mouse.click(off["x"] + b["x"], off["y"] + b["y"])
    time.sleep(10)

    hit = fr.evaluate("""
      (kw) => {
        let row = null;
        document.querySelectorAll('tr').forEach(tr => {
          if (!row && (tr.innerText||'').includes(kw) && tr.querySelector('td')) row = tr; });
        if (!row) return null;
        const b = row.getBoundingClientRect();
        return {x: b.x + 220, y: b.y + b.height/2, text: (row.innerText||'').replace(/\\s+/g,' ').slice(0,130)};
      }
    """, IMDS)
    print("命中:", hit)
    if not hit:
        print("!! 未命中"); browser.close(); raise SystemExit
    page.mouse.click(off["x"] + hit["x"], off["y"] + hit["y"]); time.sleep(3)

    ab = fr.evaluate("""
      () => { const out = [];
        document.querySelectorAll('a, td').forEach(el => {
          const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
          if (t === '应用' && b.width > 18 && b.height > 8) out.push({x: b.x+b.width/2, y: b.y+b.height/2, w: b.width}); });
        return out; }
    """)
    print("应用按钮:", ab)
    if ab:
        page.mouse.click(off["x"] + ab[-1]["x"], off["y"] + ab[-1]["y"])
        time.sleep(8)

    st = page.evaluate("""
      () => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        const sel = tree.querySelector('tr.p_AFSelected');
        return {count: tree.querySelectorAll('tr[role="treeitem"]').length,
                sel: sel ? (sel.innerText||'').trim().slice(0,60) : null,
                dialog: Array.from(document.querySelectorAll('iframe')).some(f => (f.src||'').includes('lookupDatasheet') && f.getBoundingClientRect().width > 200)};
      }
    """)
    print("应用后:", json.dumps(st, ensure_ascii=False))
    browser.close()
