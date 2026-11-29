# -*- coding: utf-8 -*-
"""第5步：对已选中的引用子节点做长度换算。填长度 -> 选米 -> 计算 -> 读回重量。"""
import sys
import time
from playwright.sync_api import sync_playwright

LEN = sys.argv[1] if len(sys.argv) > 1 else "2.415"


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    if "faces/login" in page.url:
        log("!! 登录页"); b.close(); raise SystemExit

    sel = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null; }""")
    log("当前选中节点:", sel)

    # 1) 找详情面板里的「计算」文本入口
    entry = None
    for h in page.query_selector_all("a, td, span, div"):
        try:
            if (h.inner_text() or "").strip() != "计算":
                continue
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and 10 < bx["width"] < 160 and 6 < bx["height"] < 40:
            entry = h
            break
    if not entry:
        log("!! 找不到计算入口"); page.screenshot(path="_calc_fail.png"); b.close(); raise SystemExit
    bx = entry.bounding_box()
    log(f"计算入口 @ ({bx['x']:.0f},{bx['y']:.0f}) {bx['width']:.0f}x{bx['height']:.0f}")
    entry.click(force=True)

    # 2) 等计算弹窗
    in_len = page.locator('[id="pt1:dcIngr:dc2:it5::content"]')
    ok = False
    for _ in range(20):
        time.sleep(1.2)
        try:
            if in_len.count() and in_len.first.is_visible():
                ok = True
                break
        except Exception:
            pass
    log("计算弹窗出现:", ok)
    if not ok:
        page.screenshot(path="_calc_fail.png"); b.close(); raise SystemExit

    # 3) 填长度 + 选米
    in_len.first.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(LEN, delay=60)
    page.keyboard.press("Tab")
    time.sleep(1.2)
    log("长度值:", repr(in_len.first.input_value()))

    unit = page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
        if (!s) return null;
        const o = [...s.options].find(x => x.text.trim() === '米');
        if (!o) return {now: s.selectedOptions[0] && s.selectedOptions[0].text, opts: [...s.options].map(x=>x.text.trim())};
        s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true}));
        return {now: s.selectedOptions[0].text}; }""")
    log("单位:", unit)
    time.sleep(1)

    # 4) 点弹窗内的「计算」
    dlg_btn = None
    for h in page.query_selector_all("a, td, span, button"):
        try:
            if (h.inner_text() or "").strip() != "计算":
                continue
            if not h.evaluate("(e) => !!e.closest('[id*=\"dialog2\"]')"):
                continue
            bx2 = h.bounding_box()
        except Exception:
            continue
        if bx2 and bx2["width"] > 10:
            dlg_btn = h
    if not dlg_btn:
        log("!! 弹窗内找不到计算按钮"); page.screenshot(path="_calc_fail.png"); b.close(); raise SystemExit
    log("点弹窗内计算…")
    dlg_btn.click(force=True)

    # 5) 等弹窗关闭并读重量
    w = None
    for _ in range(25):
        time.sleep(1.5)
        still = page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
            return !!(e && e.getBoundingClientRect().width > 0); }""")
        if not still:
            break
    time.sleep(2)
    st = page.evaluate("""() => { const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return {weight: g('pt1:dcIngr:dcDtail:itWeight::content'),
                unit: g('pt1:dcIngr:dcDtail:selectOneChoice3::content'),
                qty: g('pt1:dcIngr:dcDtail:insQuantity::content'),
                node: s ? (s.innerText||'').trim().replace(/\\s+/g,' ').slice(0,60) : null}; }""")
    log("计算后:", st)
    page.screenshot(path="_calc_done.png")
    b.close()
