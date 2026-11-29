# -*- coding: utf-8 -*-
"""_save_now.py —— 把当前页面的改动保存掉（删除导线节点后需要落盘，页面才能回到干净态）"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "SAVE"
    st = G.state(page)
    print("保存前:", st["tab"], "脏=", st["dirty"], "行=", st["rows"], flush=True)
    if not st["dirty"]:
        print("本来就是干净的，不用保存", flush=True)
        raise SystemExit(0)
    G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "SAVE")
    G.settle(page, 0.6, 30)
    tab = G.wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
        page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 30, 0.35)
    print("保存后页签:", tab, flush=True)
    st = G.state(page)
    print("保存后:", st["tab"], "脏=", st["dirty"], "行=", st["rows"], flush=True)
    if not tab:
        print("!! 保存未完成", flush=True)
    b.close()
