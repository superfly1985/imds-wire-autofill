# -*- coding: utf-8 -*-
"""_qty_4.py —— 只读：dump 当前引用节点与根节点的详情面板字段（id/值/只读/宽度）。"""
import json
import run_guarded as G
from playwright.sync_api import sync_playwright

JS = """() => [...document.querySelectorAll('[id^="pt1:dcIngr:dcDtail:"]')]
  .filter(e => e.id.indexOf('::content') > 0)
  .map(e => ({id: e.id.replace('pt1:dcIngr:dcDtail:', '').replace('::content', ''),
              v: (e.value !== undefined ? String(e.value) : '').slice(0, 28),
              ro: !!e.readOnly, w: Math.round(e.getBoundingClientRect().width)}))"""

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)

    def dump(tag):
        print("---", tag)
        for x in page.evaluate(JS):
            if x["w"] > 0:
                print("  ", x)

    G.select_node(page, "ASM TERM F", level=2, step="dump_ref")
    dump("引用节点")
    G.select_node(page, "LTGS", level=1, step="dump_root")
    dump("根节点")
    # 树里所有行文本（看数量前缀与计算重量是否回写）
    for r in G.rows_ext(page):
        print(r["level"], r["text"][:80])
    b.close()
