# -*- coding: utf-8 -*-
"""在组件查找页按零件号搜索并双击打开数据表（带重试，抗表格重渲染）。"""
import sys
from playwright.sync_api import sync_playwright
import run_guarded as G

PART = sys.argv[1] if len(sys.argv) > 1 else "30G971558AB"
P = "pt1:dcSear:sfMdsLU:dcSearP:"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "OPEN"

    on_search = page.evaluate("""() => !!document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content')""")
    if not on_search:
        it = G.open_func_menu(page, "OPEN_菜单", "组件查找")
        if not it:
            raise SystemExit("菜单里没有组件查找")
        page.mouse.move(900, 600); G.slp(0.2); page.mouse.click(it["x"], it["y"])
        G.switch_wait(page, "进查找页", lambda: page.evaluate(
            """()=>!!document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content')"""), 40, 0.35, "OPEN")

    # 只按零件号查，且关掉「有效的MDS」（草稿会被它过滤掉）
    for eid, val in ((P + "itNodeName::content", ""), (P + "itPartNum::content", PART)):
        cur = page.evaluate("(i)=>{const e=document.getElementById(i); return e?(e.value||''):'';}", eid)
        if cur.strip() != val:
            G.fill_page_field(page, eid, val, "OPEN_填")
    for cb in ("sbcValidMdss", "sbc1", "sbc2"):
        page.evaluate("""(id)=>{const e=document.getElementById(id); if(e && e.checked) e.click();}""",
                      P + cb + "::content")
    G.wait_ppr(page, 1.5, 0.25)
    for i in range(3):
        G._click_text(page, "查找")
        G.settle(page, 0.5, 25)
        hit = page.evaluate("""(p) => {
            const rows = [...document.querySelectorAll('tr')].filter(t => t.querySelector('td')
                && (t.innerText||'').includes(p));
            return rows.length ? rows[0].innerText.replace(/\\s+/g,' ').trim().slice(0, 90) : null; }""", PART)
        print(f"第{i+1}次查找:", hit, flush=True)
        if hit:
            break
    if not hit:
        raise SystemExit("查不到记录")

    for i in range(3):
        ok = page.evaluate("""(p) => { const rows = [...document.querySelectorAll('tr')].filter(t => t.querySelector('td')
                && (t.innerText||'').includes(p)); if (!rows.length) return false;
            const cells = rows[0].querySelectorAll('td'); const c = cells[2] || cells[cells.length-1];
            if (c) { c.scrollIntoView({block:'center'}); } return true; }""", PART)
        if not ok:
            G.slp(0.3); continue
        try:
            row = page.query_selector_all("tr")
            target = next((h for h in row if h.query_selector("td") and PART in (h.inner_text() or "")), None)
            if target:
                (target.query_selector_all("td")[2] if len(target.query_selector_all("td")) > 2 else target).dblclick(force=True)
                break
        except Exception as e:
            print("  双击重试:", str(e)[:40], flush=True)
            G.slp(0.4)
    got = G.switch_wait(page, "进数据表", lambda: page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return !!(t && t.querySelectorAll('tr[role="treeitem"]').length >= 1); }"""), 45, 0.35, "OPEN_切换")
    G.settle(page, 0.5, 20)
    st = G.state(page)
    print("打开结果:", got, "页签:", repr(st["tab"]), "行:", st["rows"], "名:", st["name"], "号:", st["part"],
          "类型:", page.evaluate("""()=>{const t=document.body.innerText||'';const m=t.match(/类型\\s*\\n?\\s*([^\\n]{0,24})/);return m?m[1].trim():'';}"""), flush=True)
    b.close()
