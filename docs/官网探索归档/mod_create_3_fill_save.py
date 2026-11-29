# -*- coding: utf-8 -*-
"""第 3 步：把新建的组件工作副本命名 + 填零件号 + 保存（系统生成 IMDS 号）。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

NAME = "LTGS.TUERSTEUERGER"
PART = "30G971558AB"
NAME_EID = "pt1:dcIngr:dcDtail:itDescription::content"
PART_EID = "pt1:dcIngr:dcDtail:itPartItemNo::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "NEW"
    st = G.state(page)
    print("状态:", repr(st["tab"]), "脏:", st["dirty"], "行:", st["rows"], "名:", st["name"], "号:", repr(st["part"]), flush=True)

    ok1 = G.fill_committed(page, NAME_EID, NAME, "NEW_命名")
    ok2 = G.fill_committed(page, PART_EID, PART, "NEW_零件号")
    st = G.state(page)
    print(f"填完: 命名={st['name']!r} 零件号={st['part']!r} 脏={st['dirty']}  ok={ok1},{ok2}", flush=True)
    if st["name"] != NAME or st["part"] != PART:
        raise SystemExit("字段没填对，停手不保存")

    G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "NEW_保存")
    G.settle(page, 0.5, 25)
    tab = G.switch_wait(page, "保存落地", lambda: (lambda t: t if t and "*" not in t else None)(
        page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
        30, 0.25, "NEW_切换")
    gid = page.evaluate("""() => { const t = document.body.innerText || '';
        const m = t.match(/(\\d{8,10})\\s*\\/\\s*0\\.0?1/); return m ? m[0] : ''; }""")
    print("保存后页签:", tab, " 识别到 ID/版本:", gid, flush=True)
    print("树:", [(r["level"], r["text"][:40]) for r in G.rows_ext(page)], flush=True)
    page.screenshot(path="_module_created.png")
    b.close()
