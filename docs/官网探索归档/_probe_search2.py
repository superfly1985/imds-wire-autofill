# -*- coding: utf-8 -*-
"""看查找结果表里到底是什么。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    out = page.evaluate("""() => {
        const res = {tables: [], rows: [], noData: ''};
        document.querySelectorAll('table').forEach(t => {
            const b = t.getBoundingClientRect();
            if (b.width > 300 && b.height > 100) res.tables.push((t.id||'-') + ' ' + Math.round(b.width) + 'x' + Math.round(b.height));
        });
        const t = document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:t1') || document.querySelector('table[id*=dcSearP]');
        if (t) {
            [...t.querySelectorAll('tr')].slice(0, 8).forEach(r => res.rows.push((r.innerText||'').replace(/\\s+/g,' ').trim().slice(0,90)));
        }
        const nd = [...document.querySelectorAll('*')].find(e => /No data|没有数据|无数据/.test((e.innerText||'')) && e.children.length === 0);
        res.noData = nd ? (nd.innerText||'').slice(0,60) : '';
        return res;
    }""")
    print("大表格:", out["tables"][:8])
    print("结果表行:", out["rows"])
    print("无数据提示:", out["noData"])
    b.close()
