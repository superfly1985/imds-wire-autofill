# -*- coding: utf-8 -*-
"""batch_558.py —— 按 BOM 里指定模块的导线行，逐件跑 run_guarded 并汇总耗时。

断点接续（2026-11-29 加，与 batch_qty.py 同款）：
  · 每件成功 → 本地台账 _wire_done.json + Portal PATCH added_flag 双写
  · 启动自动三方对账（Portal × 台账 × 官网树只读快照），
    已完成/树里已挂的件跳过；中断后直接重跑本脚本即可接续
  · 数据源默认 Portal API，不可达回退 BOM Excel
用法: python batch_558.py [模块号] [--dry] [--check] [--force]
输出: 每件一行汇总 + 步骤耗时合计表，落 _batch_summary.txt
"""
import json
import os
import subprocess
import sys
import time

import openpyxl

from batch_common import (
    Portal, load_ledger, print_report, read_tree_snapshot, reconcile, save_ledger,
)

BOM = "../../参考数据/416-2 BSMV.xlsx"
LEDGER = "_wire_done.json"
STEPS = ["S0_页面", "S1_选根", "S2_建节点", "S3_命名", "S4_引用", "S5_查找",
         "S6_应用", "S7_计算", "S8_回填", "S9_保存", "S10_复核"]


def load_rows_excel(mod):
    """回退数据源：直接读 BOM Excel（导线行）。"""
    wb = openpyxl.load_workbook(BOM, data_only=True)
    ws = wb["BOM"]
    out = []
    for r in range(2, ws.max_row + 1):
        m = str(ws.cell(r, 1).value or "").replace("_", "")
        if m != mod:
            continue
        nm = str(ws.cell(r, 5).value or "").strip()
        if nm != "导线":
            continue
        part = str(ws.cell(r, 3).value or "").replace(" ", "")
        qty = ws.cell(r, 6).value
        imds = str(ws.cell(r, 11).value or "").replace(" ", "").split("/")[0]
        if not part or qty is None:
            continue
        out.append({"part": part, "qty": str(qty), "imds": imds, "ident": ""})
    return out


def load_rows(mod):
    """首选 Portal（清洗后字段 + added_flag + part_id），不可达回退 Excel。"""
    p = Portal().try_parts(mod)
    if p is not None:
        rows = []
        for it in p["items"]:
            if it.get("ref_type") != "weight":
                continue                      # 导线/胶带按长度；论个的归 batch_qty
            if (it.get("part_type") or "") == "胶带":
                continue                      # 胶带引用带版本号有专门流程，别混进导线批
            if not it.get("part_no") or it.get("qty") in (None, ""):
                continue
            rows.append({"part": it["part_no"], "qty": str(it["qty"]),
                         "imds": str(it.get("imds_main") or ""), "ident": str(it.get("ident") or ""),
                         "part_id": it.get("id"), "added_flag": bool(it.get("added_flag"))})
        return rows, "portal"
    return load_rows_excel(mod), "excel"


def parse_timing(path):
    d = {}
    if not os.path.exists(path):
        return d
    for ln in open(path, encoding="utf-8"):
        ln = ln.rstrip("\n")
        for s in STEPS:
            if ln.startswith(s):
                parts = ln[len(s):].split()
                if parts and parts[0].endswith("s"):
                    try:
                        d[s] = float(parts[0][:-1])
                    except ValueError:
                        pass
    return d


def parse_result(part):
    p = f"_run_{part}.jsonl"
    if not os.path.exists(p):
        return None, None
    last, ok = None, False
    for ln in open(p, encoding="utf-8"):
        e = json.loads(ln)
        if e.get("step") == "S10_复核":
            ok = True
        if e.get("step") == "完成":
            last = e
    return ok, last


def recover(ds):
    """ADF 掉进 faces/error 时的恢复：菜单回查找页 → 重新打开数据表。"""
    print("   ↻ 恢复到查找页…", flush=True)
    subprocess.run([sys.executable, "_recover.py"], capture_output=True, text=True,
                   encoding="utf-8", timeout=120)
    print(f"   ↻ 重新打开 {ds}…", flush=True)
    r = subprocess.run([sys.executable, "_open_ds.py", ds], capture_output=True, text=True,
                       encoding="utf-8", timeout=180)
    tail = [x for x in (r.stdout or "").strip().split("\n") if x.strip()][-1:]
    print("   ", tail[0] if tail else "?", flush=True)


def main():
    mod = "30G971558AB"
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    dry = "--dry" in sys.argv
    check = "--check" in sys.argv
    force = "--force" in sys.argv
    if args:
        mod = args[0]
    ds_name = mod
    for x in sys.argv[1:]:
        if x.startswith("--ds="):
            ds_name = x.split("=", 1)[1].strip()
    only = None
    for x in sys.argv[1:]:
        if x.startswith("--parts="):
            only = [v.strip() for v in x.split("=", 1)[1].split(",") if v.strip()]

    rows, source = load_rows(mod)
    if only:
        rows = [r for r in rows if r["part"] in only]
    led = load_ledger(LEDGER)
    print(f"模块 {mod}（数据源={source}）：{len(rows)} 个导线件", flush=True)

    # ---- 断点对账 ----
    portal = Portal()
    snap = read_tree_snapshot()
    rep = reconcile(rows, led, snap, mod)
    print_report(rep)
    if check:
        print("\n(--check 只对账不跑件)", flush=True)
        return

    by_key = {f"{mod}|{r['ident'] or r['part']}": r for r in rows}
    plan = []
    for it in rep["items"]:
        st = it["status"]
        if force:
            plan.append(it)
            continue
        if st == "done_ledger_only" and it.get("part_id"):
            portal.mark_added(int(it["part_id"]), it["imds_main"], None)
            print(f"  + 补 Portal 回写 {it['part']}", flush=True)
            continue
        if st == "done_portal_only":
            led[it["key"]] = {"row_text": it["part"], "imds": it["imds_main"],
                              "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                              "note": "Portal 已标，台账补记"}
            save_ledger(LEDGER, led)
            print(f"  + 补台账 {it['part']}", flush=True)
            continue
        if st in ("done_both", "tree_matched"):
            if st == "tree_matched":
                # 树里确认已挂但两边都没标：补台账 + 补 Portal 回写，下次直接 done_both
                led[it["key"]] = {"row_text": it["part"], "imds": it["imds_main"],
                                  "qty": by_key[it["key"]]["qty"],
                                  "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "note": "树对账确认已挂，自动补记"}
                save_ledger(LEDGER, led)
                if it.get("part_id"):
                    portal.mark_added(int(it["part_id"]), it["imds_main"], None)
                print(f"  + {it['part']} 树里已挂 → 补台账+Portal 回写", flush=True)
                continue
            print(f"  - 跳过 {it['part']}（{st}）", flush=True)
            continue
        if st == "suspect_half":
            print(f"  ⚠ 跳过 {it['part']}（数量 0 半成品行，先人工处理）", flush=True)
            continue
        plan.append(it)

    for r in plan:
        print(f"   {r['part']}  用量={r['qty']}m  IMDS={r['imds']}", flush=True)

    results = []
    t_all = time.time()
    for it in plan:
        r = by_key[it["key"]]
        cmd = [sys.executable, "run_guarded.py", "--part", r["part"], "--imds", r["imds"],
               "--len", r["qty"], "--ds", ds_name]
        if dry:
            cmd.append("--dry")
        print(f"\n=== {r['part']} ({r['qty']}m) ===", flush=True)
        t0 = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=300)
        tail = [x for x in (proc.stdout or "").strip().split("\n") if x.strip()][-3:]
        for x in tail:
            print("   ", x, flush=True)
        ok, last = parse_result(r["part"])
        # 掉进错误页 → 自动恢复并重试一次
        if not ok:
            rec_url = subprocess.run([sys.executable, "-c",
                                      "from playwright.sync_api import sync_playwright\n"
                                      "with sync_playwright() as p:\n"
                                      " b=p.chromium.connect_over_cdp('http://localhost:9222')\n"
                                      " print(next(pg for pg in b.contexts[0].pages if 'mdsystem' in pg.url).url)\n"
                                      " b.close()"], capture_output=True, text=True,
                                     encoding="utf-8", timeout=60).stdout
            if "faces/error" in rec_url:
                recover(ds_name)
                print("   ↻ 重试本件…", flush=True)
                r2 = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=300)
                tail2 = [x for x in (r2.stdout or "").strip().split("\n") if x.strip()][-3:]
                for x in tail2:
                    print("   ", x, flush=True)
                ok, last = parse_result(r["part"])
        dur = time.time() - t0
        results.append({"part": r["part"], "len": r["qty"], "imds": r["imds"], "dur": round(dur, 1),
                        "ok": bool(ok), "steps": parse_timing(f"_timing_{r['part']}.txt"),
                        "weight": (last or {}).get("sel"), "rows": (last or {}).get("rows")})
        if ok:
            led[f"{mod}|{r['ident'] or r['part']}"] = {
                "row_text": r["part"], "imds": r["imds"], "qty": r["qty"],
                "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
            save_ledger(LEDGER, led)
            if r.get("part_id"):
                portal.mark_added(int(r["part_id"]), r["imds"], None)
        if not ok:
            print(f"!! {r['part']} 未完成，停止批次（已完成的 {len(results)-1} 件已落台账，"
                  f"重跑本脚本自动接续）", flush=True)
            break

    print("\n" + "=" * 78, flush=True)
    print(f"{'零件':<12}{'用量':>7}{'总耗时':>9}{'结果':>7}{'步数':>6}  最慢步骤", flush=True)
    print("-" * 78, flush=True)
    for x in results:
        slow = max(x["steps"].items(), key=lambda kv: kv[1]) if x["steps"] else ("-", 0)
        print(f"{x['part']:<12}{x['len']:>7}{x['dur']:>8.1f}s{'成功' if x['ok'] else '失败':>7}"
              f"{len(x['steps']):>6}  {slow[0]} {slow[1]:.1f}s", flush=True)
    print("-" * 78, flush=True)
    tot = sum(x["dur"] for x in results)
    okn = sum(1 for x in results if x["ok"])
    print(f"合计 {tot:.1f}s（含进程启动开销），成功 {okn}/{len(results)}，"
          f"平均 {tot/max(len(results),1):.1f}s/件；整批 {time.time()-t_all:.0f}s", flush=True)

    print("\n步骤耗时合计（秒）：", flush=True)
    agg = {s: round(sum(x["steps"].get(s, 0) for x in results), 1) for s in STEPS}
    for s in STEPS:
        if agg[s]:
            print(f"   {s:<12}{agg[s]:>7.1f}s  平均 {agg[s]/max(okn,1):>5.1f}s", flush=True)

    with open("_batch_summary.txt", "w", encoding="utf-8") as f:
        f.write(json.dumps(results, ensure_ascii=False, indent=1))
    print("\n明细已写 _batch_summary.txt", flush=True)


if __name__ == "__main__":
    main()
