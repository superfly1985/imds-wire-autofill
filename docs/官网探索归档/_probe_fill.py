# -*- coding: utf-8 -*-
"""实测 fill_committed 的分段耗时：数量 / 重量各做一次「改值→改回原值」。
不改最终数据（改完必定改回），最后保存并复核。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

QTY = "pt1:dcIngr:dcDtail:insQuantity::content"
WT = "pt1:dcIngr:dcDtail:itWeight::content"
CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    st = G.state(page)
    print(f"页签={st['tab']!r} 脏={st['dirty']} 行数={st['rows']}", flush=True)

    t0 = __import__("time").time()
    s = G.select_node(page, "N0370940", "FLRY", level=2, expect_name="N0370940 Wire",
                      expect_part="N0370940", step="PROBE_切回父级")
    print(f"[切回父级] {__import__('time').time()-t0:.2f}s  qty={s['qty']} w={s['weight']}", flush=True)

    def run(eid, val, tag):
        n = len(G.LOG)
        t = __import__("time").time()
        ok = G.fill_committed(page, eid, val, tag)
        dt = __import__("time").time() - t
        seg = next((e for e in G.LOG[n:] if e["step"].endswith("_分段")), {})
        print(f"[{tag:14s}] {dt:.2f}s ok={ok} 分段={ {k: v for k, v in seg.items() if k not in ('t','lv','step')} }", flush=True)

    run(QTY, "1", "PROBE_数量_同值")      # 值没变 → 看 ADF 是否还会发 PPR
    run(QTY, "2", "PROBE_数量_改值")
    run(QTY, "1", "PROBE_数量_改回")
    run(WT, "11.094", "PROBE_重量_同值")
    run(WT, "11.095", "PROBE_重量_改值")
    run(WT, "11.094", "PROBE_重量_改回")

    st = G.state(page)
    print(f"最终 qty={st['qty']} w={st['weight']} 脏={st['dirty']}", flush=True)
    if st["dirty"]:
        G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "PROBE_保存")
        G.settle(page, 0.6, 30)
        st = G.state(page)
        print(f"保存后 页签={st['tab']!r} 脏={st['dirty']}", flush=True)
    b.close()
