# -*- coding: utf-8 -*-
"""_test_rowsafe.py —— 验证：①全量读到所有行 ②面板外的行也能安全点中（自动滚动+命中校验）"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "TEST"

    rs = G.rows_ext(page)
    pb = G.tree_bounds(page)
    hidden = [r for r in rs if not r["vis"]]
    print(f"全量读到 {len(rs)} 行；不可见 {len(hidden)} 行；面板 y={pb['top']:.0f}~{pb['bottom']:.0f}", flush=True)
    if hidden:
        print("  不可见示例:", [(r['idx'], r['level'], r['y'], r['text'][:18]) for r in hidden[:5]], flush=True)

    # 拿一行最靠上的不可见行来试
    if hidden:
        tgt = sorted(hidden, key=lambda r: r["y"])[0]
        print(f"\n尝试点不可见行 idx={tgt['idx']} y={tgt['y']} 『{tgt['text'][:24]}』", flush=True)
        try:
            G.click_row_safe(page, tgt, "TEST")
            time.sleep(1.0)
            st = G.state(page)
            key = tgt["text"][:12]
            ok = key in (st["sel"] or "")
            print("点后选中:", (st["sel"] or "")[:40], "→", "命中目标 ✓" if ok else "没命中 ✗", flush=True)
        except G.Guard as e:
            print("被守卫拦下:", e, flush=True)

    rs2 = G.rows_ext(page)
    print(f"\n点完再读：{len(rs2)} 行，不可见 {len([r for r in rs2 if not r['vis']])} 行", flush=True)
    b.close()
