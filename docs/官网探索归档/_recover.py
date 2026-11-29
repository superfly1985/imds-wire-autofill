# -*- coding: utf-8 -*-
"""_recover.py —— 错误页恢复：用顶部菜单回到组件查找页（只走菜单，不 goto、不刷新）"""
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
TAB_JS = """() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||'' """


def menu_open(page, name):
    h = None
    for x in page.query_selector_all('a'):
        if (x.inner_text() or '').strip() == name:
            h = x
            break
    if not h:
        print("找不到菜单:", name)
        return False
    h.click()
    time.sleep(1.2)
    return True


def menu_item(page, text):
    return page.evaluate("""(t) => { const c = document.querySelector('.AFPopupMenuContent');
        if (!c) return null;
        for (const e of c.querySelectorAll('td')) {
            if ((e.innerText||'').trim() !== t) continue;
            const q = e.getBoundingClientRect();
            if (q.width < 15 || q.height < 8) continue;
            return {x: q.x + q.width/2, y: q.y + q.height/2, w: q.width};
        }
        return null; }""", text)


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    print("起始 URL", page.url, flush=True)

    if not menu_open(page, "功能"):
        b.close()
        raise SystemExit(1)
    it = menu_item(page, "组件查找")
    print("菜单项", it, flush=True)
    if not it:
        page.keyboard.press("Escape")
        b.close()
        raise SystemExit(1)

    page.mouse.move(900, 600)
    time.sleep(0.2)
    page.mouse.click(it["x"], it["y"])
    for i in range(20):
        time.sleep(0.5)
        if "error" not in page.url:
            break
    print("当前 URL", page.url, flush=True)
    print("标题", page.title(), flush=True)
    try:
        print("选中页签", page.evaluate(TAB_JS), flush=True)
    except Exception as e:
        print("读页签失败", e, flush=True)
    b.close()
