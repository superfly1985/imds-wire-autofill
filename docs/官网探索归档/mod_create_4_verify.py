# -*- coding: utf-8 -*-
"""第 4 步：回组件查找页查 30G971558AB，确认存在并读出 IMDS 号/版本。"""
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
    print("当前页签:", repr(st["tab"]), "行:", st["rows"], "名:", st["name"], "号:", st["part"], flush=True)
    print("详情面板 ID:", page.evaluate("""() => { const t=(document.body.innerText||'');
        const m=t.match(/ID\\s*\\/\\s*版本[^\\n]{0,40}/); return m?m[0]:''; }"""), flush=True)

    it = G.open_func_menu(page, "CHK_菜单", "组件查找")
    if not it:
        raise SystemExit("菜单里没有组件查找")
    page.mouse.move(900, 600); G.slp(0.2); page.mouse.click(it["x"], it["y"])
    fld = '[id="%s"]' % PART_EID
    G.switch_wait(page, "进查找页", lambda: page.evaluate("""(s)=>{const e=document.querySelector(s);
        return !!(e && e.getBoundingClientRect().width>20);}""", fld), 40, 0.35, "CHK")
    # 清查询条件，只按零件号查
    for eid, val in ((NAME_EID, ""), (PART_EID, DS)):
        cur = page.evaluate("(i)=>{const e=document.getElementById(i); return e? (e.value||''):'';}", eid)
        if cur.strip() != val:
            G.fill_page_field(page, eid, val, "CHK_填")
    G._click_text(page, "查找")
    G.settle(page, 0.5, 25)
    rows = page.evaluate("""() => [...document.querySelectorAll('tr')]
        .map(t => (t.innerText||'').replace(/\\s+/g,' ').trim())
        .filter(t => t && t.includes('30G971558'))""")
    print("命中行:", rows[:4], flush=True)
    page.screenshot(path="_module_found.png")
    b.close()
