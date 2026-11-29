# -*- coding: utf-8 -*-
"""_probe_rows.py —— 只读探查：在组件查找页搜一个零件号，打印命中的行（不打开、不修改）。
用法: python _probe_rows.py 30G970053J
"""
import sys
import run_guarded as G
from playwright.sync_api import sync_playwright

part = sys.argv[1] if len(sys.argv) > 1 else "30G970053J"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)

    # 保证在查找页（只走菜单，不动 URL）
    if "datasheetSearch" not in page.url:
        it = G.open_func_menu(page, "探路", "组件查找")
        if it:
            page.mouse.click(it["x"], it["y"])
            G.wait_until(lambda: page.evaluate(
                """() => !!document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content')"""), 30, 0.35)
    G.slp(0.5)

    eid = "pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content"
    nm = "pt1:dcSear:sfMdsLU:dcSearP:itNodeName::content"
    left = page.evaluate("""(id) => { const e = document.getElementById(id); return e ? e.value : ''; }""", nm)
    if (left or "").strip():
        G.fill_page_field(page, nm, "", "探路_清名称")
    G.guard(G.fill_page_field(page, eid, part, "探路_零件号"), "探", "零件号没输进去")
    G.guard(G._click_text(page, "查找"), "探", "找不到查找按钮")
    G.slp(1.5)
    G.wait_until(lambda: G._live(1.0) == 0, 5, 0.2)

    rows = page.evaluate("""() => [...document.querySelectorAll('tr')].map((tr,i)=>({i,
        t:(tr.innerText||'').trim().replace(/\\s+/g,' '), td:tr.querySelectorAll('td').length}))
        .filter(r=>r.td>=3 && r.t.length>10)""")
    print(f"== {part} 命中 {len(rows)} 行 ==")
    for r in rows:
        print(f"[{r['i']}] {r['t'][:150]}")
    b.close()
