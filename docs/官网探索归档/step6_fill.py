# -*- coding: utf-8 -*-
"""第6步：父节点回填 数量/重量/聚合物标注 -> 校验 -> 保存。校验不过就不保存。"""
import sys
import time
from playwright.sync_api import sync_playwright

WEIGHT = sys.argv[1] if len(sys.argv) > 1 else "10.3845"


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def fill(page, eid, val):
    el = page.locator(f'[id="{eid}"]').first
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(val, delay=60)
    page.keyboard.press("Tab")
    time.sleep(1.2)
    return el.input_value()


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    if "faces/login" in page.url:
        log("!! 登录页"); b.close(); raise SystemExit

    cur = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim() : null; }""")
    log("当前选中:", cur)
    if not cur or "N0370935" not in cur or "FLRY" in cur:
        log("!! 不在父节点上，停止"); b.close(); raise SystemExit

    log("数量 ->", repr(fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")))
    log("重量 ->", repr(fill(page, "pt1:dcIngr:dcDtail:itWeight::content", WEIGHT)))

    opts = page.evaluate("""() => [...document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content').options]
        .map(o => ({v: o.value, t: o.text.trim()}))""")
    log("聚合物标注选项:", opts)
    idx = next((o["v"] for o in opts if "不适用" in o["t"]), None)
    if idx is None:
        log("!! 没有『不适用』选项，停止"); b.close(); raise SystemExit
    page.evaluate("""(v) => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
        s.value = v; s.dispatchEvent(new Event('change', {bubbles:true})); }""", idx)
    time.sleep(2)

    st = page.evaluate("""() => { const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
        const t = document.getElementById('pt1:dcIngr:trStruc');
        const sel = t.querySelector('tr.p_AFSelected');
        return {qty: g('pt1:dcIngr:dcDtail:insQuantity::content'),
                weight: g('pt1:dcIngr:dcDtail:itWeight::content'),
                unit: (document.getElementById('pt1:dcIngr:dcDtail:selectOneChoice3::content').selectedOptions[0]||{}).text,
                marking: s ? (s.selectedOptions[0]||{}).text : null,
                node: sel ? (sel.innerText||'').trim() : null,
                tab: (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''}; }""")
    log("回填后:", st)

    if str(st["qty"]).strip() != "1" or not st["weight"] or float(st["weight"]) <= 0:
        log("!! 数值校验不过，不保存"); b.close(); raise SystemExit

    log("保存…")
    page.locator('[id="pt1:pt_ctbToolBarSave::icon"]').first.click(force=True)
    time.sleep(6)
    tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
    if "*" in tab:
        log("Tab 仍有 *，点击+Enter 重试")
        page.locator('[id="pt1:pt_ctbToolBarSave::icon"]').first.click(force=True)
        page.keyboard.press("Enter")
        time.sleep(8)
        tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
    log("保存后 Tab:", repr(tab))

    fin = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => (tr.innerText||'').trim().replace(/\\s+/g,' '))
            .filter(s => s.includes('N0370935') || s.includes('FLRY0.35A')); }""")
    log("相关节点:", fin)
    page.screenshot(path="_saved.png")
    b.close()
