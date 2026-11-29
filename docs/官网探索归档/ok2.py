# -*- coding: utf-8 -*-
"""只做一件事：点掉"信息"提示框里的 OK 按钮（取最小可见的那个）。"""
import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]

    cands = []
    for f in page.frames:
        for h in f.query_selector_all("a, button, span, td"):
            try:
                if (h.inner_text() or "").strip() != "OK":
                    continue
                bx = h.bounding_box()
                info = h.evaluate("(e) => e.tagName + '.' + (e.className || '')")
            except Exception:
                continue
            if not bx or bx["width"] < 8 or bx["height"] < 6:
                continue
            cands.append((bx["width"] * bx["height"], f, h, bx, info))

    cands.sort(key=lambda x: x[0])
    print("候选:", [(round(c[3]["width"]), round(c[3]["height"]), c[4][:40]) for c in cands[:5]])
    if not cands:
        print("没有 OK 按钮")
    else:
        _, f, h, bx, info = cands[0]
        print("点:", info, "@", round(bx["x"]), round(bx["y"]), round(bx["width"]), "x", round(bx["height"]),
              "| 帧:", (f.url or "")[:55])
        h.click(force=True)
        time.sleep(4)
        left = 0
        for g in page.frames:
            for h2 in g.query_selector_all("a, button, span, td"):
                try:
                    if (h2.inner_text() or "").strip() == "OK" and h2.bounding_box() and h2.bounding_box()["width"] > 8:
                        left += 1
                except Exception:
                    pass
        print("剩余 OK 元素:", left)
    page.screenshot(path="_now2.png")
    b.close()
