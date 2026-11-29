# -*- coding: utf-8 -*-
"""_qty_3.py —— 只看当前已打开的弹窗：枚举所有宽 iframe，dump 每个的控件（不改任何东西）。
"""
import json
import run_guarded as G
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    for i, el in enumerate(page.query_selector_all("iframe")):
        bx = el.bounding_box()
        if not bx or bx["width"] < 400:
            continue
        f = el.content_frame()
        if not f:
            continue
        try:
            info = f.evaluate("""(p) => ({
                n_pfx: document.querySelectorAll('[id^="'+p+'"]').length,
                cbs: [...document.querySelectorAll('input[type=checkbox]')].map(e => e.id),
                ins: [...document.querySelectorAll('input[type=text]')].map(e => e.id).slice(0, 12),
                btns: [...new Set([...document.querySelectorAll('a,button')].map(e => (e.innerText||'').trim()).filter(t => t && t.length < 14))].slice(0, 22),
                text: (document.body.innerText||'').replace(/\\s+/g,' ').slice(0, 200),
            })""", G.PFX)
        except Exception as e:
            print(f"[{i}] 读取失败 {type(e).__name__}")
            continue
        print(f"=== iframe[{i}] w={round(bx['width'])} url={(f.url or '')[-70:]}")
        print(json.dumps(info, ensure_ascii=False, indent=1))
    b.close()
