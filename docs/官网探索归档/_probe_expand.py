# -*- coding: utf-8 -*-
"""探一下展开/折叠下拉里到底有哪些菜单项（只读，点开菜单后 Esc 关掉）"""
import time
from playwright.sync_api import sync_playwright
CDP = "http://localhost:9222"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    page.keyboard.press("Escape"); time.sleep(0.4)
    r = page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:ctbExpandAll::popEl');
        if (!e) return null; const b = e.getBoundingClientRect();
        return {x: b.x + b.width/2, y: b.y + b.height/2, w: b.width}; }""")
    print("popEl:", r)
    if r:
        page.mouse.move(900, 600); time.sleep(0.2)
        page.mouse.click(r["x"], r["y"]); time.sleep(0.9)
        items = page.evaluate("""() => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c) return null;
            const b = c.getBoundingClientRect();
            return {box: [b.x, b.y, b.width, b.height],
                    items: [...c.querySelectorAll('td')].map(e => {
                        const q = e.getBoundingClientRect();
                        return [(e.innerText||'').trim(), Math.round(q.x), Math.round(q.y),
                                Math.round(q.width), Math.round(q.height)]; })}; }""")
        print("menu:", items)
    page.keyboard.press("Escape")
    b.close()
