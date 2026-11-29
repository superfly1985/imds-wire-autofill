# -*- coding: utf-8 -*-
"""最小动作：在引用弹窗的 ID 框填号 -> 点查找 -> 报结果。只做这两步。"""
import sys
import time
from playwright.sync_api import sync_playwright

IMDS = sys.argv[1] if len(sys.argv) > 1 else "560990131"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    if "faces/login" in page.url:
        print("!! 登录页"); b.close(); raise SystemExit
    fr = next((f for f in page.frames if "lookupDatasheet" in (f.url or "")
               and "Rich-Message" not in (f.url or "") and f.evaluate("() => window.innerWidth") > 200), None)
    if not fr:
        print("!! 没有可见引用弹窗"); b.close(); raise SystemExit

    # 1) 填 ID
    box = None
    for h in fr.query_selector_all(f'[id="{PFX}itModuleId::content"]'):
        if h.bounding_box() and h.bounding_box()["width"] > 1:
            box = h
    box.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(IMDS, delay=45)
    page.keyboard.press("Tab")
    time.sleep(1.5)
    print("ID 值:", repr(box.input_value()))

    # 2) 点查找
    btn = None
    for h in fr.query_selector_all("a, td, button"):
        try:
            if (h.inner_text() or "").strip() != "查找":
                continue
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and 15 < bx["width"] < 80 and bx["height"] > 8:
            btn = h
            break
    if not btn:
        print("!! 找不到查找按钮"); b.close(); raise SystemExit
    btn.click(force=True)
    print("已点查找，等结果…")

    rows = []
    for _ in range(25):
        time.sleep(1.5)
        rows = fr.evaluate("""() => [...document.querySelectorAll('tbody tr')]
            .map(tr => (tr.innerText||'').replace(/\\s+/g,' ').trim())
            .filter(t => t && t.length > 4)""")
        if any(IMDS in r for r in rows):
            break
    print("结果行数:", len(rows))
    for r in rows[:8]:
        print("  ", r[:130])
    b.close()
