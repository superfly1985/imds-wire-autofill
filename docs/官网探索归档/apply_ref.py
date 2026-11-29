# -*- coding: utf-8 -*-
"""第4步收尾：点应用 -> 确认子引用节点出现。只做这些。"""
import time
from playwright.sync_api import sync_playwright


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def tree(page):
    return page.evaluate("""() => {
        const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return null;
        return {count: t.querySelectorAll('tr[role="treeitem"]').length,
                rows: [...t.querySelectorAll('tr[role="treeitem"]')].map((tr,i) =>
                    ({i, text:(tr.innerText||'').trim().replace(/\\s+/g,' ').slice(0,55),
                      sel: tr.classList.contains('p_AFSelected')}))}; }""")


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    if "faces/login" in page.url:
        log("!! 登录页"); b.close(); raise SystemExit
    fr = next(f for f in page.frames if "lookupDatasheet" in (f.url or "")
              and "Rich-Message" not in (f.url or "") and f.evaluate("() => window.innerWidth") > 200)

    before = tree(page)
    log("应用前节点数:", before["count"] if before else None)

    btn = None
    for h in fr.query_selector_all("a, td, button"):
        try:
            if (h.inner_text() or "").strip() != "应用":
                continue
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and 15 < bx["width"] < 90 and 8 < bx["height"] < 40:
            btn = h
    if not btn:
        log("!! 找不到应用按钮"); b.close(); raise SystemExit
    log("点应用…")
    btn.click(force=True)

    closed = False
    for _ in range(40):
        time.sleep(1.5)
        if not page.evaluate("""() => [...document.querySelectorAll('iframe')]
                .some(f => (f.src||'').includes('lookupDatasheet') && f.getBoundingClientRect().width > 200)"""):
            closed = True
            break
    log("弹窗已关闭:", closed)

    time.sleep(2)
    after = tree(page)
    log("应用后节点数:", after["count"])
    for r in after["rows"]:
        mark = "▶" if r["sel"] else " "
        log(f"  {mark}{'  '*0}[{r['i']:>2}] {r['text']}")
    b.close()
