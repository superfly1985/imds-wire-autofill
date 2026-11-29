# -*- coding: utf-8 -*-
"""_finish_ref.py —— 收尾：把树里某一行（已存在的引用）的数量改成指定值并保存。
用法: python _finish_ref.py "0ˣASM TERM F MTS" 3
"""
import re
import sys
import run_guarded as G
from playwright.sync_api import sync_playwright

kw = sys.argv[1]
qty = sys.argv[2]
name = re.sub(r"^\d+ˣ", "", kw)          # 去掉数量前缀后的名字，用于保存后复核

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.mark("F0")
    s = G.select_node(page, kw, level=2, step="F_选行")
    print("选中:", s["sel"], "| 当前数量", s["qty"])
    G.mark("F1_数量")
    for i in range(4):
        st = G.state(page)
        if G._same(st["qty"], str(qty)):
            break
        G.fill_committed(page, "pt1:dcIngr:dcDtail:insQuantity::content", str(qty), "F_数量")
    st = G.state(page)
    G.guard(G._same(st["qty"], str(qty)), "F", "数量没填上", qty=st["qty"])
    print("填后数量:", st["qty"])

    G.mark("F2_保存")
    G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "F_保存")
    G.settle(page, 0.45, 25)
    G.switch_wait(page, "保存落地", lambda: (lambda t: t if t and "*" not in t else None)(
        page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
        30, 0.25, "F_切换")
    G.settle(page, 0.5, 25)
    st = G.state(page)
    print("保存后: 脏", st["dirty"], "行数", st["rows"])
    want = f"{qty}ˣ{name}"
    hit = next((r for r in G.rows_ext(page) if r["text"] == want), None)
    G.guard(hit, "F", f"保存后树上没有 {want}", rows=[r["text"][:26] for r in G.rows_ext(page)][:12])
    v = G.select_node(page, want, level=2, step="F_复核")
    print("复核:", v["sel"], "| 数量", v["qty"])
    G.guard(G._same(v["qty"], str(qty)), "F", "保存后数量不对", qty=v["qty"])
    print("OK")
    b.close()
