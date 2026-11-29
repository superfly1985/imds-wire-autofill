# -*- coding: utf-8 -*-
"""_restore_name.py —— 把误改的节点名还原成正确值并保存"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
NAME_EID = "pt1:dcIngr:dcDtail:itDescription::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "FIX"

    # 先看看现在选中/显示的是什么
    for r in G.rows_ext(page):
        if r["level"] == 2 and "N0370940" in r["text"]:
            G.click_row_safe(page, r, "FIX_点行")
            break
    G.settle(page, 0.4, 12)
    st = G.state(page)
    print("当前:", st["name"], "|", st["part"], "| 脏", st["dirty"], flush=True)

    if (st["name"] or "") != "N0370940 Wire":
        ok = G.fill_committed(page, NAME_EID, "N0370940 Wire", "FIX_还原")
        print("还原:", ok, flush=True)
        G.settle(page, 0.4, 12)
        st = G.state(page)
        print("还原后:", st["name"], "|", st["part"], "| 脏", st["dirty"], flush=True)

    if st["dirty"]:
        G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "FIX_保存")
        G.settle(page, 0.6, 30)
        tab = G.wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 25, 0.35)
        print("保存后页签:", repr(tab), flush=True)

    st = G.state(page)
    print("结束:", st["name"], "|", st["part"], "| qty", st["qty"], "| w", st["weight"],
          "| 脏", st["dirty"], "| 行", st["rows"], flush=True)
    b.close()
