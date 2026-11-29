# -*- coding: utf-8 -*-
"""删除误挂在根下的那条引用节点（仅删此节点），不保存。"""
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def rows_info(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => {
            const b = tr.getBoundingClientRect();
            return {t: (tr.innerText||'').trim().replace(/\\s+/g,' '), lvl: tr.getAttribute('aria-level'),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height),
                    sel: tr.classList.contains('p_AFSelected')}; }); }""")


def sel(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null; }""")


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    before = rows_info(page)
    log("删除前行数:", len(before), "| 选中:", sel(page))

    # 1) 选中那条 0.0g 引用
    tgt = None
    for r in before:
        if r["t"].startswith("0.0gFLRY"):
            tgt = r
    if not tgt:
        log("!! 找不到 0.0gFLRY 行"); b.close(); raise SystemExit
    log("目标行:", tgt["t"], "level", tgt["lvl"])
    page.mouse.click(tgt["x"] + 130, tgt["y"] + tgt["h"] / 2)
    time.sleep(2.5)
    log("选中确认:", sel(page))
    if "0.0gFLRY" not in (sel(page) or ""):
        log("!! 没选中目标行，停止"); b.close(); raise SystemExit

    # 2) 红色删除按钮 -> 仅删除此节点
    page.keyboard.press("Escape"); time.sleep(0.4)
    r = page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:ctbDelNode::popEl');
        const b = e.getBoundingClientRect(); return {x: b.x + b.width/2, y: b.y + b.height/2}; }""")
    page.mouse.click(r["x"], r["y"])
    pos = None
    for _ in range(25):
        time.sleep(0.2)
        pos = page.evaluate("""() => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td')) {
                if ((e.innerText||'').trim() !== '仅删除此节点') continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2}; }
            return null; }""")
        if pos:
            break
    log("菜单项:", pos)
    if not pos:
        log("!! 没出现「仅删除此节点」"); page.screenshot(path="_f_del_menu.png"); b.close(); raise SystemExit
    time.sleep(0.45)
    page.mouse.click(pos["x"], pos["y"])

    # 3) 确认框点「是」
    yes = None
    for _ in range(25):
        time.sleep(0.3)
        yes = page.evaluate("""() => { const c = [...document.querySelectorAll('a,button,td,span')]
                .filter(e => (e.innerText||'').trim() === '是');
            const vis = c.map(e => ({e, b: e.getBoundingClientRect()})).filter(o => o.b.width > 8 && o.b.height > 6);
            if (!vis.length) return null;
            vis.sort((x, y) => x.b.width*y.b.height - y.b.width*x.b.height);
            return {x: vis[0].b.x + vis[0].b.width/2, y: vis[0].b.y + vis[0].b.height/2,
                    tag: vis[0].e.tagName, n: vis.length}; }""")
        if yes:
            break
    log("确认框:", yes)
    if not yes:
        log("!! 没有确认框"); page.screenshot(path="_f_del_confirm.png"); b.close(); raise SystemExit
    page.mouse.click(yes["x"], yes["y"])

    # 等行数减少
    ok = False
    for i in range(30):
        time.sleep(0.6)
        now = rows_info(page)
        if len(now) < len(before):
            ok = True
            log(f"删除完成 {i}: {len(before)} -> {len(now)}")
            break
    if not ok:
        log("!! 行数没减少，现状:", len(rows_info(page)))
    log("现在选中:", sel(page))
    log("0.0gFLRY 是否还在:", any(r["t"].startswith("0.0gFLRY") for r in rows_info(page)))
    page.screenshot(path="_del_done.png")
    b.close()
