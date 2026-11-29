# -*- coding: utf-8 -*-
"""_probe_calc.py —— 打开计算弹窗，把它的结构（输入框/单位/按钮/提示区）dump 出来，然后 Escape 关掉
只读探查：不在弹窗里点「计算」，不改任何数据"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PC"

    st = G.state(page)
    print("页签", st["tab"], "行", st["rows"], "脏", st["dirty"], flush=True)
    rs = [r for r in G.rows_ext(page) if "Wire" in r["text"] and r["level"] == 2]
    print("导线节点", len(rs), flush=True)
    if not rs:
        raise SystemExit(0)
    G.select_node(page, "N0370940", "FLRY", level=2, expect_name="N0370940 Wire",
                  expect_part="N0370940", step="PC_选")
    G.expand_selected(page)
    G.settle(page, 0.4, 12)
    kids = [r for r in G.rows_ext(page) if r["level"] == 3 and "FLRY" in r["text"]]
    print("子引用行", [(k["idx"], k["text"][:26]) for k in kids], flush=True)
    if not kids:
        raise SystemExit(0)
    G.click_row_safe(page, kids[0], "PC_点引用")
    G.settle(page, 0.4, 12)
    print("选中", G.state(page)["sel"], flush=True)

    e = G.btn(page, "计算", 20, 130, only_a=True)
    print("计算入口", bool(e), flush=True)
    e.click(force=True)
    t0 = time.time()
    G.wait_until(lambda: page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.2)
    print("弹窗出现耗时 %.2fs" % (time.time() - t0), flush=True)
    time.sleep(0.6)

    dump = page.evaluate("""() => {
      const dlg = document.getElementById('pt1:dcIngr:dialog2');
      if (!dlg) return null;
      const fields = [...dlg.querySelectorAll('input,select,textarea')].map(e => {
        const b = e.getBoundingClientRect();
        return [e.tagName, (e.id||'').slice(-34), e.type||'', Math.round(b.width), Math.round(b.height), e.value];
      }).filter(x => x[3] > 5);
      const links = [...dlg.querySelectorAll('a,button')].map(e => {
        const b = e.getBoundingClientRect();
        return [(e.innerText||'').trim().slice(0,16), (e.id||'').slice(-24), Math.round(b.width), Math.round(b.height), (e.className||'').slice(0,18)];
      }).filter(x => x[2] > 5);
      const txt = (dlg.innerText||'').replace(/\\s+/g,' ').slice(0, 400);
      return {size: [Math.round(dlg.getBoundingClientRect().width), Math.round(dlg.getBoundingClientRect().height)],
              fields, links, txt, glass: document.querySelectorAll('.AFModalGlassPane').length};
    }""")
    print("弹窗尺寸", dump["size"], "遮罩", dump["glass"], flush=True)
    print("文本:", dump["txt"], flush=True)
    for f in dump["fields"]:
        print("  字段:", f, flush=True)
    for l in dump["links"]:
        print("  按钮:", l, flush=True)
    page.keyboard.press("Escape")
    time.sleep(0.8)
    print("Escape 后弹窗宽:", page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return e ? Math.round(e.getBoundingClientRect().width) : -1; }"""), flush=True)
    b.close()
