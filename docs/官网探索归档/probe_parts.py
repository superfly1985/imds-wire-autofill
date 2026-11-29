# -*- coding: utf-8 -*-
"""probe_parts.py —— 只读：逐个选中 L2 的 Wire 节点，读详情面板的 名称/零件号/数量/重量。
用来验证「零件号是否真的提交到服务端」。不写、不保存。
"""
import json
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"


def state(page):
    return page.evaluate("""() => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        const sel = tree ? tree.querySelector('tr.p_AFSelected') : null;
        const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        return {
          rows: tree ? tree.querySelectorAll('tr[role="treeitem"]').length : 0,
          sel: sel ? (sel.innerText||'').trim().replace(/\\s+/g,' ') : null,
          name: g('pt1:dcIngr:dcDtail:itDescription::content'),
          part: g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
          qty:  g('pt1:dcIngr:dcDtail:insQuantity::content'),
          weight: g('pt1:dcIngr:dcDtail:itWeight::content')
        }; }""")


def rows(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => {
            const b = tr.getBoundingClientRect();
            return {lv: +(tr.getAttribute('aria-level')||0),
                    text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)}; }); }""")


def main():
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        rs = rows(page)
        print("总行数", len(rs))
        out = []
        for r in rs:
            if r["lv"] != 2 or "Wire" not in r["text"]:
                continue
            page.mouse.click(r["x"] + 130, r["y"] + r["h"] / 2)
            time.sleep(1.2)
            s = state(page)
            ok = s["name"] and s["part"]
            out.append(dict(row=r["text"], name=s["name"], part=s["part"] or "",
                            qty=s["qty"], weight=s["weight"], ok=bool(ok)))
            print(("OK  " if ok else "缺号"), r["text"][:34], "| part=", repr(s["part"]),
                  "| qty=", s["qty"], "| w=", s["weight"])
        with open("_parts_probe.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        b.close()


if __name__ == "__main__":
    main()
