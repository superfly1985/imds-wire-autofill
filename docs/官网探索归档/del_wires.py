# -*- coding: utf-8 -*-
"""del_wires.py —— 删除导线零件节点（L2 含 Wire），逐个删并核对。
校验口径：L2 里「含 Wire 的节点个数」每次 -1（总行数在折叠态下不可靠）。
每步之后检查是否掉进 faces/error，掉进去立刻停手。
"""
import sys
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

CDP = "http://localhost:9222"


def wire_rows(page):
    return [r for r in G.rows_ext(page) if r["level"] == 2 and "Wire" in r["text"]]


ONLY = [x.strip().upper() for x in (sys.argv[1].split(",") if len(sys.argv) > 1 else []) if x.strip()]


def part_of(t):
    return "N0" + "".join(ch for ch in t.split("Wire")[0].split("N0")[-1] if ch.isdigit())


def healthy(page):
    return "error" not in page.url


def main():
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        G.CUR["m"] = "DEL"
        print("URL", page.url, flush=True)
        rs = wire_rows(page)
        if not rs:                          # 树可能是折叠态，先展开组件再数
            G.expand_tree(page, "仅展开组件")
            rs = wire_rows(page)
        print("待删 L2 导线节点 %d 个" % len(rs), flush=True)

        if ONLY:
            rs = [r for r in rs if part_of(r["text"]) in ONLY]
            print("按指定清单删除：%s（命中 %d）" % (",".join(ONLY), len(rs)), flush=True)

        done = []
        for i in range(len(rs)):
            cur = [r for r in wire_rows(page) if (not ONLY or part_of(r["text"]) in ONLY)]
            if not cur:
                break
            t = cur[0]["text"]
            part = part_of(t)
            print(f"\n[{i+1}] 删除 {t} → {part}（当前列 {len(cur)} 个）", flush=True)
            page.keyboard.press("Escape")
            time.sleep(0.4)
            try:
                G.delete_node(page, part, "DEL", verify_rows=False)
            except G.Guard as e:
                print("!! 删除失败，停手：", e, flush=True)
                break
            G.settle(page, 0.4, 15)
            if not healthy(page):
                print("!! 页面掉进 error，停手。URL =", page.url, flush=True)
                break
            left = len([r for r in wire_rows(page) if not ONLY or part_of(r["text"]) in ONLY])
            if left != len(cur) - 1:
                print(f"!! 校验失败：删前 {len(cur)}，删后 {left}", flush=True)
                break
            done.append(part)
            print(f"   ok  {len(cur)} -> {left}", flush=True)

        print(f"\n已删 {len(done)} 个：{done}", flush=True)
        if healthy(page):
            st = G.state(page)
            print(f"当前：{st['rows']} 行，导线 {len(wire_rows(page))} 个，脏={st['dirty']}", flush=True)
            for r in G.rows_ext(page):
                if r["level"] == 1:
                    print("   根:", r["text"], flush=True)
        else:
            print("页面异常，未做统计", flush=True)
        b.close()


if __name__ == "__main__":
    main()
