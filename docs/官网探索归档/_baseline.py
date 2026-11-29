# -*- coding: utf-8 -*-
"""_baseline.py —— 把树收回到「仅展开组件」基线（零件多时不让行数超出面板）"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "BASE"
    print("起始", G.state(page)["rows"], "行 脏=", G.state(page)["dirty"], flush=True)
    print("refresh_tree ->", G.refresh_tree(page), flush=True)
    st = G.state(page)
    rs = G.rows_ext(page)
    print("收回后", st["rows"], "行，不可见", len([r for r in rs if not r["vis"]]), "行", flush=True)
    for r in rs[:8]:
        print("   ", r["level"], r["text"][:40], flush=True)
    b.close()
