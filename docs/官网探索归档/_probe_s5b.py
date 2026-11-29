# -*- coding: utf-8 -*-
"""对照组：同一个弹窗里换一个今天明明查得到过的 ID（561164297 = N0370088 的引用件）再查一次"""
import sys, time
from playwright.sync_api import sync_playwright
import run_guarded as G

NEW = sys.argv[1] if len(sys.argv) > 1 else "561164297"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "S5B"
    fr = G.popup_frame(page)
    if not fr:
        print("没有弹窗"); raise SystemExit(0)

    def cnt():
        return fr.evaluate("""() => { const t = document.body.innerText || '';
            const m = t.match(/找到的记录总[^0-9]*(\\d+)/); return m ? m[1] : '?'; }""")

    sel = '[id="pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content"]'
    el = fr.locator(sel).first
    print("换 ID:", NEW, "当前记录数:", cnt(), flush=True)
    el.click(force=True); page.keyboard.press("Control+a")
    page.keyboard.type(NEW, delay=45); page.keyboard.press("Tab")
    G.wait_ppr(page, 2.0, 0.3); G.wait_until(lambda: G._live(1.2) == 0, 3, 0.1)
    sb = G.btn(fr, "查找", 15, 80)
    sb.click(force=True)
    for i in range(8):
        time.sleep(1)
        if cnt() not in ("0", "?"):
            break
    print("结果记录数:", cnt(), flush=True)
    rows = fr.evaluate("""() => [...document.querySelectorAll('tr')]
        .filter(r => (r.innerText||'').trim().length > 10).slice(0, 4).map(r => (r.innerText||'').replace(/[ \\t]+/g,' ').slice(0,90))""")
    for r in rows:
        print("  行:", r, flush=True)
    b.close()
