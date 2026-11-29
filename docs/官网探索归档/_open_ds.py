# -*- coding: utf-8 -*-
"""_open_ds.py —— 在组件查找页按零件号搜索并双击打开数据表（只走界面）"""
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PART = sys.argv[1] if len(sys.argv) > 1 else "30G971558AB"
PFX = "pt1:dcSear:sfMdsLU:dcSearP:"


def wait(fn, timeout=25, interval=0.4):
    t = time.time()
    while time.time() - t < timeout:
        try:
            v = fn()
        except Exception:
            v = None
        if v:
            return v
        time.sleep(interval)
    return None


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    print("URL", page.url, flush=True)

    el = page.locator('[id="%sitPartNum::content"]' % PFX).first
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(PART, delay=40)
    page.keyboard.press("Tab")
    got = wait(lambda: el.input_value().strip() == PART, 6)
    print("零件号输入:", repr(el.input_value()), "ok" if got else "FAIL", flush=True)
    if not got:
        b.close()
        raise SystemExit(1)

    btn = None
    for h in page.query_selector_all("a"):
        try:
            if (h.inner_text() or "").strip() != "查找":
                continue
            bx = h.bounding_box()
            if bx and bx["width"] > 30:
                btn = h
                break
        except Exception:
            continue
    print("查找按钮", bool(btn), flush=True)
    btn.click(force=True)

    row = wait(lambda: next((h for h in page.query_selector_all("tr")
                             if PART in (h.inner_text() or "") and h.query_selector("td")), None), 30)
    print("结果行:", (row.inner_text() or "").replace("\n", " | ")[:90] if row else None, flush=True)
    if not row:
        b.close()
        raise SystemExit(1)

    cells = row.query_selector_all("td")
    (cells[2] if len(cells) > 2 else cells[-1]).dblclick(force=True)
    print("已双击，等编辑器…", flush=True)

    ok = wait(lambda: page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return !!(t && t.querySelectorAll('tr[role="treeitem"]').length > 5); }"""), 40)
    st = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const sel = t ? t.querySelector('tr.p_AFSelected') : null;
        const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        return {rows: t ? t.querySelectorAll('tr[role="treeitem"]').length : 0,
                sel: sel ? (sel.innerText||'').trim() : null,
                name: g('pt1:dcIngr:dcDtail:itDescription::content'),
                part: g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
                tab: (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''}; }""")
    print("编辑器就绪:", ok, st, flush=True)
    b.close()
