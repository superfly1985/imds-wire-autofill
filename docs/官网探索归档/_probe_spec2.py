# -*- coding: utf-8 -*-
"""_probe_spec2.py —— 探查引用节点详情面板的「具体重量」字段（只读：只点行选中）。
上次只扫了 input/select 漏掉只读 output——这次扫 dcDtail 区域全部带 id 的可见元素。
"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PS2"

    rs = G.rows_ext(page)
    ref = next((r for r in rs if r["level"] == 3 and r["text"].startswith("0.7")), None)
    print("引用行:", ref["text"][:50] if ref else "找不到")
    if not ref:
        raise SystemExit(0)
    G.click_row_safe(page, ref, "PS2_点引用")
    G.settle(page, 0.8, 12)
    # 等面板切到引用节点（iWeight 存在且无 insQuantity）
    G.wait_until(lambda: G.ref_panel(page), 8, 0.2)
    time.sleep(0.5)

    dump = page.evaluate("""() => {
        const root = document.getElementById('pt1:dcIngr:dcDtail') || document;
        const out = [];
        for (const e of root.querySelectorAll('[id]')) {
            const bb = e.getBoundingClientRect();
            if (bb.width < 3 || bb.height < 3) continue;
            const txt = (e.innerText || e.value || '').trim();
            if (!txt) continue;
            const id = e.id;
            if (!id.includes('dcDtail')) continue;
            out.push([e.tagName, id, txt.slice(0, 40), Math.round(bb.width)]);
        }
        return out;
    }""")
    print("dcDtail 区域可见字段：")
    for x in dump:
        print("  ", x)
    b.close()
