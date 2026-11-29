# -*- coding: utf-8 -*-
"""_probe_tape.py —— 只读探查：在引用弹窗里按 IMDS 主号/全号搜索，看结果行。
用法: python _probe_tape.py 1430705332
"""
import sys
import run_guarded as G
from playwright.sync_api import sync_playwright

kw_list = sys.argv[1:] or ["1430705332"]

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)

    # 先关掉可能残留的弹窗
    for _ in range(3):
        fr = G.popup_frame(page)
        if not fr:
            break
        fr.evaluate("""() => { for (const e of document.querySelectorAll('a,button')) {
            if ((e.innerText||'').trim() === '取消' || (e.innerText||'').trim() === 'Cancel') { e.click(); return true; } } return false; }""")
        G.slp(1.2)
    G.kill_glass(page, "清理")

    # 选中根 → 黄球 → 引用
    G.select_node(page, "LTGS", level=1, step="P_选根")
    page.keyboard.press("Escape"); G.slp(0.3)
    G.guard(G.open_add_menu(page, "pt1:dcIngr:ctbAddSemiComponent", "P_黄球", "引用"), "P", "黄球菜单点不出来")
    G.click_verified(page, "引用", ".AFPopupMenuContent", "P_点引用")
    G.guard(G.switch_wait(page, "弹窗就绪", lambda: G.ready_frame(page, 0.25), 30, 0.3, "P_切换"), "P", "弹窗没开")
    fr = G.ready_frame(page, 0.25)
    G._ensure_checks(lambda: G.popup_frame(page), page,
                     ("sbcAcceptedMDSs", "sbcPublishedMDSs"), "P_范围")

    for kw in kw_list:
        G.rec("info", "P", msg=f"搜索 {kw}")
        hid = None
        for h in fr.query_selector_all(f'[id="{G.PFX}itModuleId::content"]'):
            bb = h.bounding_box()
            if bb and bb["width"] > 1:
                hid = h
        hid.click(force=True)
        page.keyboard.press("Control+a")
        G.put_text(page, G.PFX + "itModuleId::content", kw, "P_ID", fr=fr)
        since = G.NET["last"]
        page.keyboard.press("Tab")
        G.wait_ppr(page, 2.0, 0.25, since=since)
        G.slp(0.5)
        G.click_in_frame(fr, page, "查找", 15, 100)
        G.slp(2.5)
        rows = fr.evaluate("""() => [...document.querySelectorAll('tr')]
            .map(tr => (tr.innerText||'').trim().replace(/\\s+/g,' '))
            .filter(t => t.length > 12)""")
        print(f"\n=== ID={kw} 命中 {len(rows)} 行 ===")
        for t in rows[:12]:
            print("   ", t[:130])

    fr = G.popup_frame(page)
    if fr:
        fr.evaluate("""() => { for (const e of document.querySelectorAll('a,button')) {
            if ((e.innerText||'').trim() === '取消') { e.click(); return true; } } return false; }""")
        G.slp(1.0)
    print("\n已取消弹窗")
    b.close()
