# -*- coding: utf-8 -*-
"""_del_one.py —— 删除单个零件节点（零件号作为参数），删完核对导线数 -1 且页面健康"""
import sys
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
part = sys.argv[1]

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "DEL1"
    before = [r["text"] for r in G.rows_ext(page) if r["level"] == 2 and "Wire" in r["text"]]
    print("删除前 L2 导线:", before, flush=True)
    page.keyboard.press("Escape")
    time.sleep(0.4)
    G.delete_node(page, part, "DEL1", verify_rows=False)
    G.settle(page, 0.4, 15)
    after = [r["text"] for r in G.rows_ext(page) if r["level"] == 2 and "Wire" in r["text"]]
    print("删除后 L2 导线:", after, flush=True)
    st = G.state(page)
    print("行数", st["rows"], "脏", st["dirty"], "URL", page.url[-30:], flush=True)
    b.close()
