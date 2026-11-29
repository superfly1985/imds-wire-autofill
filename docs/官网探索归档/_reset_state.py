# -*- coding: utf-8 -*-
"""_reset_state.py —— 展开全部 → 保存 → 核对基线（删完导线节点后定基线用）"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "RESET"

    print("起始", G.state(page)["rows"], "行，脏=", G.state(page)["dirty"], flush=True)
    n = G.expand_tree(page, "展开全部（组件、半成组件和材料）")
    print("展开后", n, "行", flush=True)

    if G.state(page)["dirty"]:
        G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "SAVE")
        G.settle(page, 0.6, 30)
        tab = G.wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 25, 0.35)
        print("保存后页签:", repr(tab), flush=True)

    st = G.state(page)
    print("基线：", st["rows"], "行，脏=", st["dirty"], flush=True)
    G.expand_tree(page, "展开全部（组件、半成组件和材料）")
    for r in G.rows_ext(page):
        if r["level"] == 1:
            print("根:", r["text"], flush=True)
    wires = [r["text"] for r in G.rows_ext(page) if r["level"] == 2 and "Wire" in r["text"]]
    print("L2 导线节点:", wires, flush=True)
    b.close()
