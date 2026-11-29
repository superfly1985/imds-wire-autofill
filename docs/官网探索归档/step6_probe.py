# -*- coding: utf-8 -*-
"""选中父节点并列出详情面板真实字段（只读，不改值）。"""
import json
import time
from playwright.sync_api import sync_playwright


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]

    tgt = page.evaluate("""() => {
        const t = document.getElementById('pt1:dcIngr:trStruc');
        let hit = null;
        t.querySelectorAll('tr[role="treeitem"]').forEach(tr => {
            const s = (tr.innerText||'').trim();
            if (!hit && s.includes('N0370935') && !s.includes('FLRY')) hit = tr; });
        if (!hit) return null;
        const r = hit.getBoundingClientRect();
        return {x: r.x + 130, y: r.y + r.height/2, text: (hit.innerText||'').trim()}; }""")
    log("父节点:", tgt)
    if not tgt:
        b.close(); raise SystemExit
    page.mouse.click(tgt["x"], tgt["y"])
    time.sleep(4)

    cur = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim() : null; }""")
    log("选中确认:", cur)

    fields = page.evaluate("""() => {
        const out = [];
        document.querySelectorAll('[id^="pt1:dcIngr:dcDtail"]').forEach(e => {
            const tag = e.tagName.toLowerCase();
            const b = e.getBoundingClientRect();
            if (b.width < 1) return;
            if (tag === 'input' || tag === 'select' || tag === 'textarea')
                out.push({id: e.id, tag, v: e.value, txt: tag === 'select' ? (e.selectedOptions[0]||{}).text : ''});
        });
        return out; }""")
    log("详情字段:")
    for f in fields:
        print("   ", f["tag"], "|", f["id"], "| =", json.dumps(f["v"], ensure_ascii=False), f.get("txt") or "")
    b.close()
