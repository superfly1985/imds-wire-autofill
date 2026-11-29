# -*- coding: utf-8 -*-
"""把当前残留的查找弹窗关掉，并清遮罩。只关弹窗，不动树。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "CLOSE"
    print("当前弹窗:", bool(G.popup_frame(page)), flush=True)
    if G.popup_frame(page):
        G.close_popup(page, "CLOSE")
    G.kill_glass(page, "CLOSE")
    G.settle(page, 0.4, 12)
    print("关后弹窗:", bool(G.popup_frame(page)), flush=True)
    print("页签:", G.state(page)["tab"], "行数:", G.state(page)["rows"],
          "脏:", G.state(page)["dirty"], flush=True)
    b.close()
