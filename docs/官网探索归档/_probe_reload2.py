# -*- coding: utf-8 -*-
"""_probe_reload2.py —— 测「填字段触发重载」的检测效果与耗时（无论成败都还原）"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
NAME = "pt1:dcIngr:dcDtail:itDescription::content"
PART = "pt1:dcIngr:dcDtail:itPartItemNo::content"
GOOD = "N0370940 Wire"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "P2"
    try:
        for r in G.rows_ext(page):
            if r["level"] == 2 and "N0370940" in r["text"]:
                G.click_row_safe(page, r, "P2_点行")
                break
        G.settle(page, 0.4, 12)
        st = G.state(page)
        print("起点:", st["name"], "|", st["part"], flush=True)

        # A: 标记元素 → 改名 → Tab → 立刻 settle（旧做法，0.3s 静默）
        t0 = time.time()
        G._mark_el(page, NAME)
        el = page.locator(f'[id="{NAME}"]').first
        el.click(force=True); page.keyboard.press("Control+a")
        page.keyboard.type("N0370940 WireX", delay=35); page.keyboard.press("Tab")
        G.settle(page, 0.3, 10)
        a = time.time() - t0
        dead = page.evaluate("(id) => { const e = document.getElementById(id); return !e || !e.getAttribute('data-rmark'); }", NAME)
        print(f"A 旧做法(固定 settle)：{a:.2f}s，元素已被替换={dead}", flush=True)

        # B: 立刻填零件号，看会不会被吃掉（这就是用户说的现象）
        t0 = time.time()
        okb = G.fill_committed(page, PART, "N0370940", "P2_零件号")
        print(f"B 紧接着填零件号：{'成功' if okb else '失败'}，{time.time()-t0:.2f}s，"
              f"值={page.locator(f'[id=\"{PART}\"]').first.input_value()!r}", flush=True)

        # C: 填回原名
        t0 = time.time()
        okc = G.fill_committed(page, NAME, GOOD, "P2_还原")
        print(f"C 还原名字：{'成功' if okc else '失败'}，{time.time()-t0:.2f}s", flush=True)
    finally:
        G.settle(page, 0.4, 15)
        st = G.state(page)
        print("落点:", st["name"], "|", st["part"], "| 脏", st["dirty"], flush=True)
        if (st["name"] or "") != GOOD:
            print("!! 需要人工还原，当前名 =", st["name"], flush=True)
        b.close()
