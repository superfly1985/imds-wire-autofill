# -*- coding: utf-8 -*-
"""第 1 步：进组件查找页，确认 30G971558AB 已被删除（只查不建）。"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

DS = "30G971558AB"
PART_EID = "pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content"
NAME_EID = "pt1:dcSear:sfMdsLU:dcSearP:itNodeName::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "CHK"
    st = G.state(page)
    print("当前:", page.url[-38:], "页签:", repr(st["tab"]), "脏:", st["dirty"], "行:", st["rows"], flush=True)

    # 已经在查找页就不用再导航
    on_search = page.evaluate("""() => { const e = document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content');
        return !!(e && e.getBoundingClientRect().width > 20); }""")
    print("已在查找页:", on_search, flush=True)
    if not on_search:
        it = G.open_func_menu(page, "CHK_菜单", "组件查找")
        if not it:
            raise SystemExit("菜单里没有『组件查找』")
        G.page_mouse = None
        page.mouse.move(900, 600); G.slp(0.2)
        page.mouse.click(it["x"], it["y"])
        ok = G.switch_wait(page, "进查找页",
                           lambda: page.evaluate("""() => { const e = document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content');
                               return !!(e && e.getBoundingClientRect().width > 20); }"""), 40, 0.35, "CHK")
        print("进查找页:", ok, flush=True)

    # 清掉可能残留的查询条件（名称框曾把查询搞死）
    for eid, val in ((NAME_EID, ""), (PART_EID, DS)):
        cur = page.evaluate("(i)=>{const e=document.getElementById(i); return e? (e.value||''):'';}", eid)
        if cur.strip() != val:
            G.fill_page_field(page, eid, val, "CHK_填")
    print("零件号框:", page.evaluate("(i)=>{const e=document.getElementById(i); return e? e.value:null;}", PART_EID), flush=True)

    G._click_text(page, "查找")
    G.settle(page, 0.4, 20)
    rows = page.evaluate("""() => [...document.querySelectorAll('tr')]
        .map(t => (t.innerText||'').replace(/\\s+/g,' ').trim())
        .filter(t => t && t.length < 200 && /30G971558|没有找到|No data/i.test(t))""")
    print("结果行:", rows[:6], flush=True)
    body = page.evaluate("""() => { const t = document.body.innerText||'';
        const m = t.match(/没有找到[^\\n]{0,40}|No data[^\\n]{0,40}|共[^\\n]{0,12}条/); return m ? m[0] : ''; }""")
    print("提示文字:", body, flush=True)
    page.screenshot(path="_module_check.png")
    b.close()
