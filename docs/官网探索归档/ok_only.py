# -*- coding: utf-8 -*-
"""只做一件事：关掉"信息"提示框（点 OK）。不碰别的。"""
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]

    hit = None
    for f in page.frames:
        for h in f.query_selector_all("a, td, button, span, div"):
            try:
                t = (h.inner_text() or "").strip()
                if t != "OK":
                    continue
                box = h.bounding_box()
            except Exception:
                continue
            if box and box["width"] > 10 and box["height"] > 6:
                hit = (f, h, box, h.evaluate("() => document.querySelectorAll('a,td,button,span,div').length"))
                break
        if hit:
            break

    if not hit:
        print("没找到 OK 按钮")
    else:
        f, h, box, _ = hit
        print("OK 位置:", round(box["x"]), round(box["y"]), round(box["width"]), "x", round(box["height"]),
              "| 所在帧:", (f.url or "")[:60])
        h.click(force=True)
        time.sleep(4)
        print("已点击 OK")

    # 回报现状（只读）
    fr = next((x for x in page.frames if "lookupDatasheet" in (x.url or "")
               and "Rich-Message" not in (x.url or "")), None)
    st = page.evaluate("""() => ({
        ok_left: [...document.querySelectorAll('a,td,span')].filter(e => (e.innerText||'').trim() === 'OK' && e.getBoundingClientRect().width > 10).length,
        dialog: [...document.querySelectorAll('iframe')].some(f => (f.src||'').includes('lookupDatasheet') && f.getBoundingClientRect().width > 200)})""")
    print("现状:", st)
    if fr:
        print("弹窗结果行:", fr.evaluate("""() => [...document.querySelectorAll('tr')]
            .filter(tr => tr.querySelector('td') && tr.getBoundingClientRect().width > 100)
            .map(tr => (tr.innerText||'').replace(/\\s+/g,' ').slice(0,90)).slice(-4)"""))
    b.close()
