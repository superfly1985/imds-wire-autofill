# -*- coding: utf-8 -*-
"""_probe_del4.py —— 菜单项属性排查 + 试「仅删除此节点」"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
Q = "删除包括当前节点在内的整个子树"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "PD4"

    rows = G.rows_ext(page)
    tgt = next((x for x in rows if "N0370935" in x["text"] and x["level"] == 2), None)
    if not tgt:
        print("没有 N0370935 节点，已删除？行数:", len(rows), flush=True)
        raise SystemExit(0)
    G.click_row_safe(page, tgt, "PD4_选中")
    time.sleep(1.2)
    print("选中:", G.state(page)["sel"], flush=True)

    # 打开菜单：每次先 Escape 关掉可能残存的菜单
    opened = False
    for i in range(5):
        page.keyboard.press("Escape"); time.sleep(0.3)
        G.safe_click(page, "pt1:dcIngr:ctbDelNode::popEl", "PD4_下拉")
        time.sleep(0.8)
        if G.menu_center(page, Q, 3):
            opened = True
            print("菜单已展开（第%d次）" % (i + 1), flush=True)
            break
    print("opened:", opened, flush=True)

    attrs = page.evaluate("""() => { const c = document.querySelector('.AFPopupMenuContent');
        if (!c) return null;
        const cb = c.getBoundingClientRect();
        return {cont: [Math.round(cb.x), Math.round(cb.y), Math.round(cb.width), Math.round(cb.height)],
                items: [...c.querySelectorAll('td')].map(e => {
                    const b = e.getBoundingClientRect();
                    if (b.width < 15) return null;
                    const s = getComputedStyle(e);
                    return [(e.innerText||'').trim().slice(0,26), Math.round(b.x), Math.round(b.y),
                            Math.round(b.width), Math.round(b.height),
                            e.className, e.getAttribute('aria-disabled'), s.color, s.pointerEvents];
                }).filter(Boolean)}; }""")
    print("菜单:", attrs, flush=True)

    if opened:
        # 优先按用户口径「整个子树」；命中校验用 elementFromPoint
        info = page.evaluate(G.HIT_JS, [Q, ".AFPopupMenuContent"])
        print("HIT:", info, flush=True)
        if info:
            page.mouse.move(info["x"], info["y"]); time.sleep(0.15)
            page.mouse.down(); time.sleep(0.06); page.mouse.up()
            time.sleep(2.5)
            page.screenshot(path="shot_del_3_subtree.png")
            st = page.evaluate("""() => ({rows: document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]').length,
                yes: [...document.querySelectorAll('a,td,span')].some(e => (e.innerText||'').trim()==='是' && e.getBoundingClientRect().width>4 && e.getBoundingClientRect().width<80),
                txt: (document.body.innerText||'').includes('您确定要删除吗')})""")
            print("点整个子树后:", st, flush=True)
            if st["yes"] or st["txt"]:
                G.click_verified(page, "是", None, "PD4_确认")
                time.sleep(2.5)
                print("确认后行数:", page.evaluate("""() => document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]').length"""), flush=True)
    b.close()
