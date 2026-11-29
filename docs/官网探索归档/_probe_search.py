# -*- coding: utf-8 -*-
"""看查找页当前状态：零件号框的值、结果表有没有行。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    print("URL:", page.url)
    print("零件号框值:", page.evaluate("""() => { const e = document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content');
        return e ? e.value : 'MISSING'; }"""))
    print("主文档 tr 数:", page.evaluate("() => document.querySelectorAll('tr').length"))
    print("含 30G971558 的 tr:", page.evaluate("""() => [...document.querySelectorAll('tr')]
        .map(t => (t.innerText||'').replace(/\\s+/g,' ').trim()).filter(t => t.includes('30G971558')).slice(0, 5)"""))
    print("表格文本片段:", page.evaluate("""() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0, 400)"""))
    page.screenshot(path="_probe_search.png")
    b.close()
