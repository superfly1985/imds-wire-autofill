# -*- coding: utf-8 -*-
"""_probe_reload.py —— 验证「填字段触发的重载」能否被检测到、耗时多少（可逆实验）"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"
NAME_EID = "pt1:dcIngr:dcDtail:itDescription::content"
PART_EID = "pt1:dcIngr:dcDtail:itPartItemNo::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page)
    G.CUR["m"] = "PROBE"

    st = G.select_node(page, "N0370940", "FLRY", level=2, expect_name="N0370940 Wire",
                       step="PROBE_选中")
    print("初始:", st["name"], "|", st["part"], "| qty", st["qty"], "| w", st["weight"], flush=True)

    # 1) 改成临时值，看是否触发重载、值是否保住
    t0 = time.time()
    mk = G._mark_el(page, NAME_EID)
    el = page.locator(f'[id="{NAME_EID}"]').first
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type("N0370940 WireX", delay=35)
    page.keyboard.press("Tab")
    time.sleep(0.15)
    reloaded = G.wait_reload(page, NAME_EID)
    print(f"改名后：检测到重载={reloaded}，耗时 {time.time()-t0:.2f}s，值={el.input_value()!r}", flush=True)
    time.sleep(1.0)
    print("   1s 后值:", repr(el.input_value()), flush=True)

    # 2) 立刻填零件号，看是否会被这次重载吃掉（模拟原来的 bug）
    t0 = time.time()
    ok = G.fill_committed(page, PART_EID, "N0370940", "PROBE_零件号")
    print(f"填零件号：{'成功' if ok else '失败'}，耗时 {time.time()-t0:.2f}s，值={page.locator(f'[id=\"{PART_EID}\"]').first.input_value()!r}", flush=True)

    # 3) 改回原名
    t0 = time.time()
    ok = G.fill_committed(page, NAME_EID, "N0370940 Wire", "PROBE_还原")
    print(f"还原名字：{'成功' if ok else '失败'}，耗时 {time.time()-t0:.2f}s", flush=True)

    G.settle(page, 0.4, 15)
    st2 = G.state(page)
    print("结束状态:", st2["name"], "|", st2["part"], "| qty", st2["qty"], "| w", st2["weight"],
          "| 脏", st2["dirty"], flush=True)
    b.close()
