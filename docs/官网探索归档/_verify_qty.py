# -*- coding: utf-8 -*-
"""_verify_qty.py —— 终检：逐个 L2 节点读「ID/版本 + 数量 + 名称」，与 BOM 对账。

用法: python _verify_qty.py 30G971558AB

判据与坑：
  · 引用节点的「命名」是只读文本，state()['name'] 读不到 → 用详情面板整体文本解析；
  · 点行后详情面板是异步切换的，读太快会拿到**上一个节点**的 ID（实测串了 4 个节点）
    → 每点一行都等到「节点ID」变化才读，节点ID 每个节点唯一，可当同步信号。
"""
import re
import sys

import openpyxl
import run_guarded as G
from playwright.sync_api import sync_playwright

BOM = "../../参考数据/416-2 BSMV.xlsx"
mod = sys.argv[1] if len(sys.argv) > 1 else "30G971558AB"
SKIP_KINDS = {"导线", "胶带"}
PANEL_JS = """() => { const e = document.getElementById('pt1:dcIngr:dcDtail');
    return (e ? e.innerText : document.body.innerText || '').replace(/\\s+/g, ' '); }"""

wb = openpyxl.load_workbook(BOM, data_only=True)
ws = wb["BOM"]
want = []
for r in range(2, ws.max_row + 1):
    if str(ws.cell(r, 1).value or "").replace("_", "") != mod:
        continue
    kind = str(ws.cell(r, 5).value or "").strip()
    if kind in SKIP_KINDS:
        continue
    part = str(ws.cell(r, 3).value or "").strip()
    qty = str(ws.cell(r, 6).value or "").strip()
    imds = str(ws.cell(r, 11).value or "").replace(" ", "")
    if part and imds:
        want.append({"part": part, "kind": kind, "qty": qty, "imds": imds})
print(f"BOM 期望 {len(want)} 件（不含导线/胶带）")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(G.CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.mark("V")
    got = []
    prev_nid = None
    for r in G.rows_ext(page):
        if r["level"] != 2 or "Wire" in r["text"]:
            continue      # 导线是自建节点，不参与本次「论个」对账
        G.click_row_safe(page, r, "V_点行")
        # ADF 的详情面板是「一个字段一个字段」刷新的：点完行立刻读，会读到
        # 「命名已经是新节点、ID 还是上一个节点」的混合态（实测错位好几格）。
        # 所以连续两次全文一致、且含本节点命名，才算稳定。
        nm = re.sub(r"^\d+ˣ", "", r["text"]).strip()
        last, val = None, None
        G.slp(0.5)                      # 先给一次服务端往返的时间，否则读到的是上一个节点
        for _ in range(8):
            t = page.evaluate(PANEL_JS)
            G.slp(0.5)                  # 间隔必须够长：面板会「稳定但落后一格」地停一会儿
            t2 = page.evaluate(PANEL_JS)
            if t == t2 and nm and nm in t2:
                val = t2
                break
            last = t2
        if not val:
            print(f"  !! 面板没稳定：{r['text'][:40]}")
            continue
        t = page.evaluate(PANEL_JS)
        m = re.search(r"ID\s*/\s*版本\s*([0-9]+)\s*/\s*([0-9.]+)", t)
        q = G.state(page)["qty"]
        got.append({"row": r["text"], "id": m.group(1) if m else "?",
                    "ver": m.group(2) if m else "?", "qty": q})
        print(f"  L2 {r['text'][:44]:<44} ID={got[-1]['id']:>10}/{got[-1]['ver']:<5} 数量={q}")

    print("\n== 对账 ==")
    pool = list(got)
    bad = 0
    for w in want:
        main = w["imds"].split("/")[0].strip()
        hit = next((x for x in pool if x["id"] == main and (x["qty"] or "").strip() == w["qty"]), None)
        if hit:
            pool.remove(hit)
            print(f"  OK  {w['kind']:<4} {w['part']:<16} ×{w['qty']:<4} → {hit['row'][:40]}")
        else:
            near = next((x for x in pool if x["id"] == main), None)
            bad += 1
            print(f"  BAD {w['kind']:<4} {w['part']:<16} ×{w['qty']:<4} IMDS {main}"
                  f"  实际: {near['row'][:40] + ' 数量=' + str(near['qty']) if near else '树里没有'}")
    others = [x for x in pool if "Wire" not in x["row"]]
    if others:
        print("\n  树里多出来的非导线节点：")
        for x in others:
            print(f"    {x['row'][:50]}  ID={x['id']} 数量={x['qty']}")
    print(f"\n结论：{'全部对账通过' if bad == 0 else f'{bad} 件不符'}")
    b.close()
