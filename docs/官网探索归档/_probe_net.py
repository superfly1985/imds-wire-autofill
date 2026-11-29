# -*- coding: utf-8 -*-
"""抓现场：改值时 Tab 之后 4 秒内到底发了哪些请求（url/类型/起止）。"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

QTY = "pt1:dcIngr:dcDtail:insQuantity::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    st = G.state(page)
    print(f"页签={st['tab']!r} 脏={st['dirty']} qty={st['qty']}", flush=True)

    log = []
    t00 = time.time()
    def on_req(r):
        if r.resource_type in G.REQ_TYPES:
            log.append(("START", round(time.time() - t00, 2), r.resource_type, r.url[:100]))
    def on_done(r):
        if r.resource_type in G.REQ_TYPES:
            log.append(("DONE ", round(time.time() - t00, 2), r.resource_type, r.url[:100]))
    page.on("request", on_req)
    page.on("requestfinished", on_done)

    el = page.locator(f'[id="{QTY}"]').first
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type("2", delay=22)
    since = G.NET["last"]
    print("Tab 前的 NET.last:", round(since, 3), flush=True)
    page.keyboard.press("Tab")
    # 手动轮询 4s，打印 NET 变化
    for i in range(20):
        time.sleep(0.2)
        print(f"  +{0.2*(i+1):.1f}s  NET.last={G.NET['last']:.3f} (delta={G.NET['last']-since:+.3f}) "
              f"pending={len(G.NET['pending'])} live_since={G._live_since(since)}", flush=True)
    print("--- 请求流水 ---", flush=True)
    for x in log:
        print("  ", x, flush=True)
    # 改回
    page.locator(f'[id="{QTY}"]').first.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type("1", delay=22)
    page.keyboard.press("Tab")
    time.sleep(2.0)
    print("改回后 qty=", G.state(page)["qty"], flush=True)
    b.close()
