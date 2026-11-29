# -*- coding: utf-8 -*-
"""_probe_del.py —— 只探测：点删除下拉箭头后菜单是否出现、菜单项文本与坐标"""
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

MENU_JS = """() => { const c = document.querySelector('.AFPopupMenuContent');
    if (!c) return null;
    const b = c.getBoundingClientRect();
    if (b.width < 20) return null;
    return {box: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)],
            items: [...c.querySelectorAll('td')].map(e => { const q = e.getBoundingClientRect();
                return [(e.innerText||'').trim(), Math.round(q.x), Math.round(q.y),
                        Math.round(q.width), Math.round(q.height)]; })
                .filter(x => x[0] && x[3] > 15 && x[4] > 8)}; }"""

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    page.keyboard.press("Escape")
    time.sleep(0.5)

    rect = page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:ctbDelNode::popEl');
        if (!e) return null; const b = e.getBoundingClientRect();
        return {x: b.x + b.width/2, y: b.y + b.height/2, w: b.width, h: b.height}; }""")
    print("popEl:", rect, flush=True)

    page.mouse.move(900, 600); time.sleep(0.3)
    page.mouse.move(rect["x"], rect["y"], steps=2)
    page.mouse.down(); time.sleep(0.05); page.mouse.up()
    time.sleep(1.0)
    print("菜单:", page.evaluate(MENU_JS), flush=True)

    if not page.evaluate(MENU_JS):
        print("再试一次：直接 click", flush=True)
        page.mouse.click(rect["x"], rect["y"])
        time.sleep(1.2)
        print("菜单2:", page.evaluate(MENU_JS), flush=True)

    page.keyboard.press("Escape")
    b.close()
