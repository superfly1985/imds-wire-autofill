# -*- coding: utf-8 -*-
"""_probe_del3.py —— 删「0ˣ 无子引用」节点：点删除菜单项前后各截一张图，看真实反应"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
OUT = "shot_del_"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "PD3"

    rows = G.rows_ext(page)
    print("当前行数:", len(rows), flush=True)
    for x in rows:
        print("  ", x["idx"], "L%d" % x["level"], x["text"][:40], flush=True)

    tgt = next((x for x in rows if "N0370935" in x["text"] and x["level"] == 2), None)
    if not tgt:
        print("没有 N0370935 节点，结束", flush=True)
        raise SystemExit(0)
    G.click_row_safe(page, tgt, "PD3_选中")
    time.sleep(1.2)
    print("选中:", G.state(page)["sel"], flush=True)

    page.keyboard.press("Escape")
    time.sleep(0.4)
    G.safe_click(page, "pt1:dcIngr:ctbDelNode::popEl", "PD3_下拉")
    time.sleep(0.9)
    page.screenshot(path=OUT + "1_menu.png")
    m = G.menu_center(page, "删除包括当前节点在内的整个子树")
    print("菜单项坐标:", m, flush=True)
    # 看菜单项本身是否可用、文案全貌
    mi = page.evaluate("""() => [...document.querySelectorAll('.AFPopupMenuContent td, .AFPopupMenuContent a, .AFPopupMenuContent span')]
        .map(e => ({t: (e.innerText||'').trim().slice(0,30),
                    r: e.getBoundingClientRect(),
                    dis: (e.className||'')}))
        .filter(x => x.t && x.r.width > 4)
        .map(x => [x.t, Math.round(x.r.x), Math.round(x.r.y), Math.round(x.r.width), x.dis.slice(0,40)])""")
    for it in mi:
        print("  菜单项:", it, flush=True)

    G.click_verified(page, "删除包括当前节点在内的整个子树", ".AFPopupMenuContent", "PD3_点删除")
    time.sleep(3.0)
    page.screenshot(path=OUT + "2_after.png")
    info = page.evaluate("""() => {
        const ov = [...document.querySelectorAll('div')].filter(e => {
            const s = getComputedStyle(e), b = e.getBoundingClientRect();
            return b.width > 150 && b.height > 50 && (s.position === 'fixed' || s.position === 'absolute')
                   && +s.zIndex > 100 && e.offsetParent !== null; })
            .map(e => [(e.id||e.className||'').slice(0,50),
                        Math.round(e.getBoundingClientRect().width),
                        Math.round(e.getBoundingClientRect().height),
                        (e.innerText||'').replace(/\\s+/g,' ').slice(0,70)]);
        const ifr = [...document.querySelectorAll('iframe')].map(f => [f.id,
                    Math.round(f.getBoundingClientRect().width), f.src.slice(0,60)]);
        return {ov, ifr,
                rows: document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]').length}; }""")
    print("浮层:", info.get("ov"), flush=True)
    print("iframe:", info.get("ifr"), flush=True)
    print("行数:", info.get("rows"), flush=True)
    b.close()
