# -*- coding: utf-8 -*-
"""_verify_all.py —— 只读终检：逐个数 L2 导线节点，读 名称/零件号/数量/重量，并与 用量×密度 对账"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
EXPECT = {  # 558AB BOM 用量，按 4.3 g/m（0.35 线）；0088 是 FLRY0.5 -> 6.6
    "N0370088": (2.67, 6.6), "N0370977": (0.46, 4.3), "N0370988": (0.48, 4.3),
    "N0370955": (0.64, 4.3), "N0370930": (0.49, 4.3), "N0370935": (2.45, 4.3),
    "N0370940": (2.58, 4.3),
}

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "VERIFY"
    st = G.state(page)
    print(f"页签={st['tab']!r} 脏={st['dirty']} 行数={st['rows']}", flush=True)
    rs = [r for r in G.rows_ext(page) if r["level"] == 2 and "Wire" in r["text"]]
    print(f"L2 导线 {len(rs)} 个", flush=True)
    bad = 0
    for r in rs:
        part = "N0" + "".join(c for c in r["text"].split("Wire")[0].split("N0")[-1] if c.isdigit())
        try:
            s = G.select_node(page, part, "FLRY", level=2, expect_name=f"{part} Wire",
                              expect_part=part, step="VERIFY_" + part)
        except G.Guard as e:
            print(f"BAD {part} 选中/同步失败：{e}", flush=True)
            bad += 1
            continue
        q, dens = EXPECT.get(part, (None, None))
        exp = round(q * dens, 4) if q else None
        got = float(s["weight"] or 0)
        mk = (G._marking_text(page) or "").strip()[:4]
        ok = (s["name"] == f"{part} Wire") and (s["part"] == part) and s["qty"] == "1" \
             and exp is not None and abs(got - exp) < 0.01 and mk.startswith("不适用")
        if not ok:
            bad += 1
        print(f"{'OK ' if ok else 'BAD'} {part:<10} 名称={s['name']!r:<18} 零件号={s['part']!r:<12} "
              f"数量={s['qty']} 重量={got} 期望={exp} 标注={mk}", flush=True)
    print(f"\n不合格 {bad} / {len(rs)}", flush=True)
    for r in G.rows_ext(page):
        if r["level"] == 1:
            print("根节点:", r["text"], flush=True)
    b.close()
