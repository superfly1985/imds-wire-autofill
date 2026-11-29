# -*- coding: utf-8 -*-
"""_clean_one.py —— 一个进程内完成：重开数据表(拿新视图) → 删掉残留节点 → 保存落盘"""
import sys
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
PART = sys.argv[1] if len(sys.argv) > 1 else "N0370088"
DS = sys.argv[2] if len(sys.argv) > 2 else "30G971558AB"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "CLEAN"
    st = G.reopen_datasheet(page, DS, "CLEAN_重开")
    print("重开后行数", st["rows"], flush=True)
    try:
        G.expand_tree(page, "仅展开组件")
    except Exception:
        pass
    rs = [r for r in G.rows_ext(page) if PART in r["text"] and r["level"] == 2]
    if not rs:
        print("没有需要清理的节点", flush=True)
    else:
        G.delete_node(page, PART, "CLEAN_删", drop=1, verify_rows=False)
        G.settle(page, 0.4, 12)
        left = [r for r in G.rows_ext(page) if PART in r["text"]]
        print("删除后残留", len(left), flush=True)
    G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "CLEAN_保存")
    G.settle(page, 0.6, 30)
    tab = G.wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
        page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 30, 0.35)
    print("保存后页签", tab, "URL", page.url, flush=True)
    b.close()
