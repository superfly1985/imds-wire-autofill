# -*- coding: utf-8 -*-
"""_probe_calc2.py —— 针对胶带引用行（当前树里已展开的 L3）探查计算弹窗结构。
只读：不点「计算」按钮，Escape 关弹窗，不提交任何值。
"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PC2"

    rs = G.rows_ext(page)
    ref = next((r for r in rs if r["level"] == 3 and r["text"].startswith("0.02")), None)
    print("引用行:", ref["text"][:50] if ref else "找不到")
    if not ref:
        raise SystemExit(0)
    G.click_row_safe(page, ref, "PC2_点引用")
    G.settle(page, 0.5, 12)
    print("选中:", G.state(page)["sel"])

    e = G.wait_until(lambda: G.btn(page, "计算", 20, 130, only_a=True), 8, 0.3)
    print("计算入口:", bool(e))
    e.click(force=True)
    t0 = time.time()
    G.wait_until(lambda: G.calc_open(page), 15, 0.2)
    print("弹窗出现耗时 %.2fs" % (time.time() - t0))
    time.sleep(0.8)

    dump = page.evaluate("""() => {
      const dlg = document.getElementById('pt1:dcIngr:dialog2');
      if (!dlg) return null;
      const fields = [...dlg.querySelectorAll('input,select,textarea,span,label')].map(e => {
        const bb = e.getBoundingClientRect();
        return [e.tagName, (e.id||''), e.type||'', Math.round(bb.width),
                (e.value !== undefined ? e.value : (e.innerText||'')).trim().slice(0, 30)];
      }).filter(x => x[3] > 5 && (x[4] || x[2]));
      return {txt: (dlg.innerText||'').replace(/\\s+/g,' ').slice(0, 400), fields};
    }""")
    print("弹窗文本:", dump["txt"])
    print("弹窗元素:")
    seen = set()
    for f in dump["fields"]:
        key = (f[0], f[1], f[4])
        if key in seen or (not f[1] and f[0] == 'SPAN'):
            continue
        seen.add(key)
        print("  ", f)
    page.keyboard.press("Escape")
    time.sleep(0.8)
    print("Escape 后弹窗宽:", page.evaluate(
        """() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return e ? Math.round(e.getBoundingClientRect().width) : -1; }"""))
    b.close()
