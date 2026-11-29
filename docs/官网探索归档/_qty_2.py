# -*- coding: utf-8 -*-
"""_qty_2.py —— 点红块「引用」后逐帧观察 8 秒：iframe / 对话框 / 遮罩 出现了什么。
"""
import json
import time
import run_guarded as G
from playwright.sync_api import sync_playwright

RED = "pt1:dcIngr:ctbAddComponent"


def open_menu(page, base_id, want="引用", step="probe"):
    rp = G.rect_of(page, base_id + "::popEl")
    G.guard(rp, step, f"找不到 {base_id} 下拉")
    for how in ("坐标", "JS", "坐标2", "JS2"):
        G.kill_glass(page, step)
        if how.startswith("坐标"):
            page.mouse.move(900, 620)
            G.slp(0.2)
            page.mouse.move(rp["x"], rp["y"], steps=2)
            page.mouse.down(); G.slp(0.05); page.mouse.up()
        else:
            page.evaluate("""(id) => { const e = document.getElementById(id); if (e) e.click(); }""",
                          base_id + "::popEl")
        if G.menu_center(page, want, 2.2):
            return True
        G.slp(0.25)
    return False


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.select_node(page, "LTGS", level=1, step="P2_选根")
    G.guard(open_menu(page, RED, "引用", "P2_红块"), "P2", "红块菜单点不出来")
    print("菜单项:", page.evaluate("""() => [...document.querySelectorAll('.AFPopupMenuContent')]
        .map(c => [...c.querySelectorAll('a,td')].map(e => (e.innerText||'').trim()).filter(Boolean)).flat()"""))
    G.click_verified(page, "引用", ".AFPopupMenuContent", "P2_点引用")
    t0 = time.time()
    for i in range(80):
        time.sleep(0.4)
        d = page.evaluate("""() => ({
            ifr: [...document.querySelectorAll('iframe')].map(f => ({id:f.id, w:Math.round(f.getBoundingClientRect().width), src:(f.getAttribute('src')||'').slice(-52)})).filter(x => x.w > 200),
            maxw: Math.max(0, ...[...document.querySelectorAll('iframe')].map(f => Math.round(f.getBoundingClientRect().width))),
            glass: document.querySelectorAll('.AFModalGlassPane').length,
            menus: document.querySelectorAll('.AFPopupMenuContent').length,
            busy: document.querySelectorAll('.AFBusyIndicator,.AFLoadingIndicator,.af_messaging').length,
        })""")
        if i % 5 == 0:
            print(f"{time.time()-t0:4.1f}s 宽iframe={len(d['ifr'])} maxw={d['maxw']} glass={d['glass']} menus={d['menus']} busy={d['busy']}")
        if d["ifr"]:
            print(f"{time.time()-t0:4.1f}s 出现宽 iframe:")
            print(json.dumps(d["ifr"], ensure_ascii=False, indent=1))
            break
    b.close()
