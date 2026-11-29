# -*- coding: utf-8 -*-
"""_open_mod.py —— 只读打开某模块数据表并打印树（按模块零件号搜索）。"""
import sys
import run_guarded as G
from playwright.sync_api import sync_playwright

mod = sys.argv[1] if len(sys.argv) > 1 else "30G971558AB"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    st = G.reopen_datasheet(page, mod, "打开模块", confirm="否")
    print("打开后:", st["tab"], "行数", st["rows"], "脏", st["dirty"])
    for r in G.rows_ext(page):
        print(f"  L{r['level']} {r['text'][:80]}")
    b.close()
