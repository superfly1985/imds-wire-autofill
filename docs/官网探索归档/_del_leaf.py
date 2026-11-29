# -*- coding: utf-8 -*-
"""_del_leaf.py —— 用新版 delete_node 删掉剩下的叶子节点（读菜单禁用态再决定点哪项）"""
import sys
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
prefix = sys.argv[1] if len(sys.argv) > 1 else "N0370935"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "DELL"
    rows = G.rows_ext(page)
    print("行数前:", len(rows), flush=True)
    if not any(prefix in r["text"] for r in rows):
        print("已无该节点", flush=True)
        raise SystemExit(0)
    try:
        G.delete_node(page, prefix, "回退_删叶", drop=1)
        print("删除成功", flush=True)
    except Exception as e:
        print("删除失败:", e, flush=True)
    rows = G.rows_ext(page)
    print("行数后:", len(rows), flush=True)
    for r in rows:
        print("  ", r["idx"], "L%d" % r["level"], r["text"][:40], flush=True)
    try:
        G.report_timing()
    except Exception:
        pass
    b.close()
