# -*- coding: utf-8 -*-
"""_probe_ref2.py —— 选中 FLRY 引用行后导出它自己的详情面板字段"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PREF3"
    print("sel:", G.state(page)["sel"], flush=True)
    dump = page.evaluate("""() => [...document.querySelectorAll('[id^="pt1:dcIngr:dcDtail:"]')]
        .filter(e => e.id.indexOf('::content') > 0 && ['INPUT','SELECT'].indexOf(e.tagName) >= 0)
        .map(e => { const b = e.getBoundingClientRect();
            return [e.id.replace('pt1:dcIngr:dcDtail:', '').replace('::content', ''),
                    e.tagName, e.readOnly === true, Math.round(b.width), e.value]; })
        .filter(x => x[3] > 5)""")
    for x in dump:
        print("  ", x, flush=True)
    txt = page.evaluate("""() => { const d = document.getElementById('pt1:dcIngr:dcDtail');
        return d ? (d.innerText || '').replace(/[ \\t]+/g, ' ').slice(0, 700) : ''; }""")
    print("面板文本:", txt.replace("\n", " | ")[:600], flush=True)
    b.close()
