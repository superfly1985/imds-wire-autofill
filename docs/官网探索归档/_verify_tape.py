# -*- coding: utf-8 -*-
"""_verify_tape.py —— 胶带两件终检：树行存在性 + 选中节点读详情面板（数量/重量）。

点树行只改变选中，不改数据；全程不碰保存/删除类按钮。
"""
import sys
import time

from playwright.sync_api import sync_playwright

from run_guarded import CDP, install_watch, rows_ext, state, click_row_safe, slp

TAPES = [
    # 重量 = 长度 × 单件密度：节点数量恒为 1（与导线同语义），长度挂在引用行上
    {"part": "N10707401", "len": "0.003", "weight": "0.024", "name_hint": "Coroplast"},
    {"part": "N10509502", "len": "0.276", "weight": "0.76038", "name_hint": "certoplast"},
]


def main():
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        install_watch(page)

        rows = rows_ext(page)
        fails = []
        for t in TAPES:
            # 自建节点行文本形如 `N 107 074 01 Tape`；引用行以 0.0g/重量 开头
            cand = [r for r in rows if r["level"] == 2
                    and t["part"].replace(" ", "") in r["text"].replace(" ", "")]
            if not cand:
                print(f"FAIL {t['part']}: 树里找不到节点行")
                fails.append(t["part"])
                continue
            r = cand[0]
            click_row_safe(page, r, "终检_点行")
            slp(0.6)
            # 详情面板逐字段刷新会落后一格：0.5s 两次全文一致 + 含本节点命名才判稳
            expect_name = r["text"]
            last = None
            for _ in range(10):
                s = state(page)
                snap = (s["name"], s["part"], s["qty"], s["weight"])
                if snap == last and t["part"] in (s["part"] or ""):
                    break
                last = snap
                time.sleep(0.5)
            s = state(page)
            wt = (s["weight"] or "").strip()
            # ①节点重量 = 长度×密度 ②紧跟的引用子行重量前缀非 0.0g（长度真的传下去了）
            idx = r["idx"]
            kid = next((x for x in rows if x["idx"] > idx and x["level"] > r["level"]), None)
            kid_ok = bool(kid and not kid["text"].startswith("0.0g"))
            wt_ok = wt.replace("g", "") == t["weight"]
            print(f"{'OK ' if wt_ok and kid_ok else 'FAIL'} {t['part']}  重量={wt!r}(期望{t['weight']}) "
                  f"数量={s['qty']!r} 引用行={kid['text'][:40] if kid else '无'}")
            if not (wt_ok and kid_ok):
                fails.append(t["part"])

        st = state(page)
        print(f"\n树: tab={st['tab']!r} dirty={st['dirty']} rows={st['rows']} 根选中={st['sel']!r}")
        print("全部通过 ✓" if not fails else f"不合格: {fails}")
        b.close()
        sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
