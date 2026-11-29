# -*- coding: utf-8 -*-
"""batch_qty.py —— 按 BOM 批量添加「论个」的零件（端子/连接器/卡钉/扎带）。

与 batch_558.py（导线，按长度算克重）的区别：这里走 mode=qty，
红块「添加组件 → 引用」→ 按 IMDS 主号查找 → 双击入树 → 填数量 → 保存。

用法:
  python batch_qty.py 30G971558AB            # 跑全部未完成的
  python batch_qty.py 30G971558AB --dry      # 只跑到填数量前
  python batch_qty.py 30G971558AB --only 1911,1987
"""
import argparse
import json
import os
import subprocess
import sys
import time

import openpyxl

BOM = "../../参考数据/416-2 BSMV.xlsx"
LEDGER = "_qty_done.json"
# 胶带（Tape）在 BOM 里的「系统用量」是 0.003 / 0.276 这种小数，
# 既不是件数也不确定是米还是千克 —— 引用方式与论个的件不同，先不混进这一批。
SKIP_KINDS = {"导线", "胶带"}


def load_rows(mod):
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


def load_ledger():
    if os.path.exists(LEDGER):
        try:
            return json.load(open(LEDGER, encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_ledger(d):
    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mod")
    ap.add_argument("--ds", default="", help="模块零件号（脏页面重开时按它搜索，如 30G971558AB）")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true", help="忽略已完成台账，重跑")
    a = ap.parse_args()

    rows = load_rows(a.mod)
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    if only:
        rows = [r for r in rows if r["ident"] in only]
    led = load_ledger()
    done = set() if a.force else {f'{a.mod}|{r["ident"]}' for r in rows if f'{a.mod}|{r["ident"]}' in led}

    print(f"== {a.mod}: 待跑 {len(rows) - len(done)} / 共 {len(rows)}（跳过已完成 {len(done)}）==")
    results = []
    t_all = time.time()
    for r in rows:
        key = f'{a.mod}|{r["ident"]}'
        if key in done:
            print(f"  - 跳过 {r['part']} ({r['kind']}) — 台账已完成")
            continue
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
            led[key] = {"row_text": r["part"], "imds": r["imds"], "qty": r["qty"],
                        "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
            save_ledger(led)

    print("\n================ 汇总 ================")
    for x in results:
        print(f"  {'OK ' if x['ok'] else 'NG '} {x['sec']:>6}s  {x['kind']:<6} {x['part']}")
    okn = sum(1 for x in results if x["ok"])
    print(f"成功 {okn}/{len(results)}，总耗时 {round(time.time() - t_all, 1)}s")


if __name__ == "__main__":
    main()
