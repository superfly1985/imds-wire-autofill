# -*- coding: utf-8 -*-
"""batch_qty.py —— 按 BOM 批量添加「论个」的零件（端子/连接器/卡钉/扎带）。

与 batch_558.py（导线，按长度算克重）的区别：这里走 mode=qty，
红块「添加组件 → 引用」→ 按 IMDS 主号查找 → 双击入树 → 填数量 → 保存。

用法:
  python batch_qty.py 30G971558AB            # 对账后跑全部待跑件（断点自动接续）
  python batch_qty.py 30G971558AB --dry      # 只跑到填数量前
  python batch_qty.py 30G971558AB --only 1911,1987
  python batch_qty.py 30G971558AB --check    # 只做三方对账，不跑件
  python batch_qty.py 30G971558AB --force    # 忽略台账/树已挂，全部重跑

断点接续（2026-11-29 加）：
  · 每件成功 → 本地台账 _qty_done.json + Portal PATCH added_flag 双写
  · 重启后自动三方对账（Portal × 台账 × 官网树只读快照）：
    台账/Portal 已完成、树里已挂的件跳过；数量 0 半成品行标出不碰
  · 数据源默认 Portal API（清洗后字段），不可达回退 BOM Excel
"""
import argparse
import subprocess
import sys
import time

import openpyxl

from batch_common import (
    Portal, classify_tree_rows, load_ledger, print_report, read_tree_snapshot,
    reconcile, save_ledger,
)

BOM = "../../参考数据/416-2 BSMV.xlsx"
LEDGER = "_qty_done.json"
SKIP_KINDS = {"导线", "胶带"}


def load_rows_excel(mod):
    """回退数据源：直接读 BOM Excel（原始脏值，ident/数量/主号都可能带空格）。"""
    wb = openpyxl.load_workbook(BOM, data_only=True)
    ws = wb["BOM"]
    out = []
    for r in range(2, ws.max_row + 1):
        m = str(ws.cell(r, 1).value or "").replace("_", "")
        if m != mod:
            continue
        kind = str(ws.cell(r, 5).value or "").strip()
        if kind in SKIP_KINDS:
            continue
        part = str(ws.cell(r, 3).value or "").strip()
        ident = str(ws.cell(r, 4).value or "").strip()
        qty = ws.cell(r, 6).value
        imds = str(ws.cell(r, 11).value or "").replace(" ", "")
        if not part or not imds or qty in (None, ""):
            continue
        out.append({"row": r, "part": part, "ident": ident, "qty": str(qty),
                    "imds": imds, "kind": kind})
    return out


def load_rows(mod):
    """首选 Portal API（清洗后 part_no/imds_main/qty + added_flag + part_id），
    Portal 不可达回退 Excel。返回 (rows, source)。
    """
    p = Portal().try_parts(mod)
    if p is not None:
        rows = []
        for it in p["items"]:
            kind = it.get("part_type") or ""
            if kind in SKIP_KINDS or it.get("ref_type") != "quantity":
                continue
            if not it.get("part_no") or not it.get("imds_main") or it.get("qty") in (None, ""):
                continue
            rows.append({"row": None, "part": it["part_no"], "ident": str(it.get("ident") or ""),
                         "qty": str(it["qty"]), "imds": str(it["imds_main"]),
                         "kind": kind or "论个", "part_id": it.get("id"),
                         "added_flag": bool(it.get("added_flag")),
                         "added_version": it.get("added_version")})
        return rows, "portal"
    return load_rows_excel(mod), "excel"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mod")
    ap.add_argument("--ds", default="", help="模块零件号（脏页面重开时按它搜索，如 30G971558AB）")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--check", action="store_true", help="只做三方对账并打印报告，不跑件")
    ap.add_argument("--force", action="store_true", help="忽略台账/树已挂，全部重跑")
    a = ap.parse_args()

    rows, source = load_rows(a.mod)
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    if only:
        rows = [r for r in rows if r["ident"] in only]
    led = load_ledger(LEDGER)
    print(f"== {a.mod}: 数据源={source}，论个件 {len(rows)} 个 ==")

    # ---- 断点对账：Portal × 台账 × 官网树 ----
    portal = Portal()
    snap = read_tree_snapshot()
    rep = reconcile(rows, led, snap, a.mod)
    print_report(rep)

    if a.check:
        print("\n(--check 只对账不跑件；确认现场后去掉 --check 直接跑即可断点接续)")
        return

    by_key = {f'{a.mod}|{r["ident"] or r["part"]}': r for r in rows}
    plan = []
    for it in rep["items"]:
        st = it["status"]
        if a.force:
            if st != "todo":
                print(f"  ↻ --force 重跑 {it['part']}（原状态 {st}）")
            plan.append(it)
            continue
        if st == "done_ledger_only" and it.get("part_id"):
            portal.mark_added(int(it["part_id"]), it["imds_main"],
                              led[it["key"]].get("qty"))
            print(f"  + 补 Portal 回写 {it['part']}")
            continue
        if st == "done_portal_only":
            src = next((r for r in rows if (r["ident"] or r["part"]) in (it["ident"], it["part"])), {})
            led[it["key"]] = {"row_text": it["part"], "imds": it["imds_main"],
                              "qty": str(src.get("qty") or "?"),
                              "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                              "note": "Portal 已标，台账补记"}
            save_ledger(LEDGER, led)
            print(f"  + 补台账 {it['part']}")
            continue
        if st in ("done_both", "tree_matched"):
            if st == "tree_matched":
                # 树里确认已挂但两边都没标：补台账 + 补 Portal 回写，下次直接 done_both
                src = by_key[it["key"]]
                led[it["key"]] = {"row_text": it["part"], "imds": it["imds_main"],
                                  "qty": str(src.get("qty") or "?"),
                                  "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "note": "树对账确认已挂，自动补记"}
                save_ledger(LEDGER, led)
                if it.get("part_id"):
                    portal.mark_added(int(it["part_id"]), it["imds_main"], src.get("qty"))
                print(f"  + {it['part']} 树里已挂 → 补台账+Portal 回写")
                continue
            print(f"  - 跳过 {it['part']}（{st}）")
            continue
        if st == "suspect_half":
            print(f"  ⚠ 跳过 {it['part']}（数量 0 半成品行在树上，先人工补数量或删除）")
            continue
        plan.append(it)

    if not plan:
        print("\n全部完成，没有待跑件。")
        return
    print(f"\n== 待跑 {len(plan)} 件 ==")

    results = []
    t_all = time.time()
    for it in plan:
        r = by_key[it["key"]]
        cmd = [sys.executable, "run_guarded.py", "--mode", "qty",
               "--part", r["part"], "--ident", r["ident"],
               "--imds", r["imds"], "--qty", r["qty"]]
        # --ds 必须是「模块零件号」（重开时填的是查找页的『零件号』框），不是 IMDS 号；
        # IMDS 号只用于引用弹窗里的 ID 框。
        cmd += ["--ds", a.ds or a.mod]
        if a.dry:
            cmd += ["--dry"]
        print(f"\n>>> [{r['kind']}] {r['part']} × {r['qty']}  IMDS {r['imds']}  ident {r['ident']}")
        t0 = time.time()
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        dt = round(time.time() - t0, 1)
        ok = "结果: 成功" in (p.stdout or "")
        for ln in (p.stdout or "").splitlines():
            if ln.strip().startswith(("WARN", "FAIL", "!!", "结果:")):
                print("   ", ln.strip()[:160])
        if p.returncode != 0 and not ok:
            print("    stderr:", (p.stderr or "")[-300:])
        results.append({"part": r["part"], "kind": r["kind"], "ok": ok, "sec": dt})
        print(f"    {'✅' if ok else '❌'} {dt}s")
        if ok:
            led[it["key"]] = {"row_text": r["part"], "imds": r["imds"], "qty": r["qty"],
                              "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
            save_ledger(LEDGER, led)
            if r.get("part_id"):          # Excel 回退源没有 part_id，跳过回写
                portal.mark_added(int(r["part_id"]), r["imds"], r["qty"])

    print("\n================ 汇总 ================")
    for x in results:
        print(f"  {'OK ' if x['ok'] else 'NG '} {x['sec']:>6}s  {x['kind']:<6} {x['part']}")
    okn = sum(1 for x in results if x["ok"])
    print(f"成功 {okn}/{len(results)}，总耗时 {round(time.time() - t_all, 1)}s")


if __name__ == "__main__":
    main()
