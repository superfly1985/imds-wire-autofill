# -*- coding: utf-8 -*-
"""_qty_1.py —— 探路：红块「添加组件」下拉 → 引用弹窗，只打开并 dump 结构，不做查找/不落盘。
"""
import json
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
        m = G.menu_center(page, want, 2.2)
        if m:
            items = page.evaluate("""() => [...document.querySelectorAll('.AFPopupMenuContent')]
                .map(c => [...c.querySelectorAll('a,td')].map(e => (e.innerText||'').trim())
                .filter(t => t && t.length < 24)).flat()""")
            G.rec("info", step, msg=f"菜单展开（{how}）", items=list(dict.fromkeys(items))[:12])
            return True
        G.rec("warn", step, msg=f"第 {how} 次没出菜单")
        G.slp(0.25)
    return False


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.mark("qty1")
    st = G.state(page)
    print("页面:", st["tab"], "行数", st["rows"], "选中", st["sel"], "脏", st["dirty"])
    G.guard(st["rows"] > 0, "P", "数据表没打开")

    # 红块只在选中「自建节点」时可点（选中引用节点时置灰）
    s = G.select_node(page, "LTGS", level=1, step="P_选根")
    print("选中根:", s["sel"], "lv", s["selLevel"])

    ok = open_menu(page, RED, "引用", "P_红块")
    G.guard(ok, "P", "红块菜单点不出来")
    G.click_verified(page, "引用", ".AFPopupMenuContent", "P_点引用")
    fr_ok = G.switch_wait(page, "引用弹窗就绪", lambda: G.ready_frame(page, 0.25), 30, 0.3, "P_切换")
    print("弹窗就绪:", fr_ok)
    fr = G.ready_frame(page, 0.25) if fr_ok else None
    if fr:
        info = fr.evaluate("""() => {
            const cbs = [...document.querySelectorAll('input[type=checkbox]')].map(e => e.id).slice(0, 12);
            const ins = [...document.querySelectorAll('input[type=text]')].map(e => e.id).slice(0, 12);
            const btns = [...document.querySelectorAll('a,button')].map(e => (e.innerText||'').trim())
                         .filter(t => t && t.length < 12);
            return {url: location.href.slice(-60), cbs, ins, btns: [...new Set(btns)].slice(0, 20)};
        }""")
        print(json.dumps(info, ensure_ascii=False, indent=1))
    b.close()
