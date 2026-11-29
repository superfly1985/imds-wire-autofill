# -*- coding: utf-8 -*-
"""_probe_ref.py —— 只看不改：选中一条 FLRY 引用行，dump 详情面板里所有字段(id/只读/值)
目的：确认「引用行的重量能否手填」，以及密度是否在树行文本里直接可读"""
import sys
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
PART = sys.argv[1] if len(sys.argv) > 1 else "N0370940"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PREF"

    st = G.state(page)
    print("页签", st["tab"], "行", st["rows"], "脏", st["dirty"], flush=True)
    rows = G.rows_ext(page)
    wire = next((r for r in rows if PART in r["text"] and r["level"] == 2), None)
    if not wire:
        print("找不到", PART); raise SystemExit(0)
    G.select_node(page, PART, "FLRY", level=2, expect_name=f"{PART} Wire",
                  expect_part=PART, step="PREF_选")
    G.expand_selected(page)
    G.settle(page, 0.4, 12)
    rows = G.rows_ext(page)
    i = next(r["idx"] for r in rows if PART in r["text"] and r["level"] == 2)
    child = next((r for r in rows if r["level"] == 3 and r["idx"] > i and "FLRY" in r["text"]), None)
    print("引用行文本:", child["text"] if child else None, flush=True)
    if child:
        import re
        m = re.search(r"\(([\d.]+)g/m\)", child["text"])
        print("从行文本解析密度:", m.group(1) if m else None, "g/m", flush=True)
    G.click_row_safe(page, child, "PREF_点引用")
    G.settle(page, 0.4, 12)
    print("选中:", G.state(page)["sel"], flush=True)
    dump = page.evaluate("""() => [...document.querySelectorAll('[id^="pt1:dcIngr:dcDtail:"]')]
        .filter(e => /::content$/.test(e.id) && ['INPUT','SELECT'].includes(e.tagName))
        .map(e => { const b = e.getBoundingClientRect();
            return [(e.id||'').replace('pt1:dcIngr:dcDtail:','').replace('::content',''),
                    e.tagName, e.readOnly === true, e.disabled === true,
                    Math.round(b.width), e.value]; })
        .filter(x => x[4] > 5)""")
    for x in dump:
        print("  字段:", x, flush=True)
    b.close()
