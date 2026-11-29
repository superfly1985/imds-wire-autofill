# -*- coding: utf-8 -*-
"""探查：引用弹窗里到底有哪些复选框/面板结构。只读，不做任何点击。"""
import sys
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    ctx = b.contexts[0]
    page = next((pg for pg in ctx.pages if "mdsystem" in pg.url), None)
    print("URL:", page.url if page else None)
    frames = page.frames
    for i, f in enumerate(frames):
        print(f"[{i}] name={f.name!r} url={f.url[:90]}")
    # 找 lookup 弹窗
    for el in page.query_selector_all('iframe[src*="lookupDatasheet"]'):
        bx = el.bounding_box()
        print("iframe box:", bx, "id:", el.get_attribute("id"))
    fr = None
    for el in page.query_selector_all('iframe[src*="lookupDatasheet"]'):
        try:
            bx = el.bounding_box()
            if bx and bx["width"] > 200:
                fr = el.content_frame()
                break
        except Exception:
            continue
    if fr is None:
        print("!! 没有可见的 lookup 弹窗（弹窗可能已被关掉）")
        sys.exit(0)
    info = fr.evaluate("""() => {
        const out = {ids: [], cbs: [], panels: []};
        document.querySelectorAll('[id]').forEach(e => {
            const id = e.id;
            if (/sbc|sbcA|Checkbox|cb/i.test(id)) out.cbs.push(id + ' |' + e.tagName + '|checked=' + (e.checked===undefined?'-':e.checked));
            if (e.tagName === 'INPUT' && e.type === 'checkbox') out.cbs.push('[INPUT] ' + id + ' checked=' + e.checked + ' name=' + e.name);
            if (/showDetailItem|disclosure|panelTab/i.test(id)) out.panels.push(id + ' |' + (e.className||'').slice(0,60));
        });
        out.total = document.querySelectorAll('[id]').length;
        out.text = (document.body.innerText||'').replace(/\\s+/g,' ').slice(0, 600);
        return out;
    }""")
    print("total ids:", info["total"])
    print("--- checkbox 类 ---")
    for x in info["cbs"][:40]:
        print("   ", x)
    print("--- 面板 ---")
    for x in info["panels"][:20]:
        print("   ", x)
    print("--- 正文 ---")
    print(info["text"])
    print("--- 目标元素 ---")
    for k in ("sbcAcceptedMDSs::content", "sbcPublishedMDSs::content", "itModuleId::content"):
        print(k, fr.evaluate("(i)=>{const e=document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:'+i); return e? ('found w='+e.getBoundingClientRect().width) : 'MISSING';}", k))
