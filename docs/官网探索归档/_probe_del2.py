# -*- coding: utf-8 -*-
"""_probe_del2.py —— 删无子节点的节点时，看点了菜单项之后到底弹出什么"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "PD2"

    r = next(x for x in G.rows_ext(page) if "N0370935" in x["text"] and x["level"] == 2)
    G.click_row_safe(page, r, "PD2_选中")
    time.sleep(1.2)
    print("选中:", G.state(page)["sel"], flush=True)

    page.keyboard.press("Escape"); time.sleep(0.4)
    G.safe_click(page, "pt1:dcIngr:ctbDelNode::popEl", "PD2_下拉")
    time.sleep(0.9)
    print("菜单:", bool(G.menu_center(page, "删除包括当前节点在内的整个子树")), flush=True)
    G.click_verified(page, "删除包括当前节点在内的整个子树", ".AFPopupMenuContent", "PD2_点删除")
    time.sleep(2.5)

    info = page.evaluate("""() => {
        const dlg = [...document.querySelectorAll('div')].filter(e => {
            const b = e.getBoundingClientRect();
            return b.width > 200 && b.height > 60 && /确定|删除|确认/.test(e.innerText || ''); })
            .map(e => [(e.innerText || '').replace(/\\s+/g, ' ').slice(0, 90),
                        Math.round(e.getBoundingClientRect().width)]);
        const btns = [...document.querySelectorAll('a,button,span,td')].filter(e => {
            const t = (e.innerText || '').trim(); const b = e.getBoundingClientRect();
            return ['是', '否', '确定', '取消', 'OK', 'Yes', 'No'].includes(t) && b.width > 4 && b.width < 90; })
            .map(e => [(e.innerText || '').trim(), Math.round(e.getBoundingClientRect().x),
                        Math.round(e.getBoundingClientRect().y)]);
        return {dlg, btns, rows: document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]').length}; }""")
    print("对话框:", info.get("dlg"), flush=True)
    print("按钮:", info.get("btns"), "行数:", info.get("rows"), flush=True)
    b.close()
