# -*- coding: utf-8 -*-
"""看当前页面：点『功能』后菜单里到底有哪些项。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    print("URL:", page.url)
    print("tab:", G.state(page)["tab"], "rows:", G.state(page)["rows"], "dirty:", G.state(page)["dirty"])
    print("弹窗:", bool(G.popup_frame(page)), "遮罩:", G.clear_glass(page, "PROBE"))
    page.keyboard.press("Escape"); G.slp(0.4)
    ok = G._click_text(page, "功能")
    print("点功能:", ok)
    G.slp(1.2)
    items = page.evaluate("""() => [...document.querySelectorAll('.AFPopupMenuContent td')]
        .map(e => (e.innerText||'').trim()).filter(t => t && t.length < 20)""")
    print("菜单项:", items)
    page.screenshot(path="_probe_menu.png")
    b.close()
