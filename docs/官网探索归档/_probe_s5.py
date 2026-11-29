# -*- coding: utf-8 -*-
"""_probe_s5.py —— 手工复现查找：读 ID → 重填 → 等提交 → 点查找 → 看记录数"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "S5P"

    def rec_count(fr):
        try:
            return fr.evaluate("""() => { const t = document.body.innerText || '';
                const m = t.match(/找到的记录总[^0-9]*(\\d+)/);
                if (m) return m[1];
                return t.includes('No data') ? 'No data' : '?'; }""")
        except Exception as e:
            return f"err {e}"

    fr = G.popup_frame(page)
    print("弹窗:", bool(fr), "记录数:", rec_count(fr) if fr else "-", flush=True)
    if not fr:
        raise SystemExit(0)

    sel = '[id="pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content"]'
    el = fr.locator(sel).first
    print("当前 ID:", el.input_value(), flush=True)
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type("931354087", delay=45)
    page.keyboard.press("Tab")
    G.wait_ppr(page, 2.0, 0.3)
    G.wait_until(lambda: G._live(1.2) == 0, 3, 0.1)
    print("重填后 ID:", el.input_value(), flush=True)

    sb = G.btn(fr, "查找", 15, 80)
    print("查找按钮:", bool(sb), flush=True)
    sb.click(force=True)
    for i in range(10):
        time.sleep(1)
        n = rec_count(fr)
        if n not in ("0", "?"):
            print(f"{i+1}s 记录数:", n, flush=True)
            break
    else:
        print("等 10s 后记录数:", rec_count(fr), flush=True)

    dump = fr.evaluate("""() => ({ rows: document.querySelectorAll('tr').length,
        txt: (document.body.innerText || '').replace(/[ \\t]+/g, ' ').slice(0, 200) })""")
    print("行数:", dump["rows"], flush=True)
    print("正文:", dump["txt"].replace("\n", " | ")[:180], flush=True)
    b.close()
