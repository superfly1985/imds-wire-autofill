# -*- coding: utf-8 -*-
"""batch_558.py —— 按 BOM 里指定模块的导线行，逐件跑 run_guarded 并汇总耗时。
用法: python batch_558.py [模块号] [--dry]
输出: 每件一行汇总 + 步骤耗时合计表，落 _batch_summary.txt
"""
import json
import os
import subprocess
import sys
import time

import openpyxl

BOM = "../../参考数据/416-2 BSMV.xlsx"
MOD = "30G971558AB"
STEPS = ["S0_页面", "S1_选根", "S2_建节点", "S3_命名", "S4_引用", "S5_查找",
         "S6_应用", "S7_计算", "S8_回填", "S9_保存", "S10_复核"]


def load_rows(mod):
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
        out.append((part, str(qty), imds))
    return out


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
    mod = MOD
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    if args:
        mod = args[0]
    rows = load_rows(mod)
    only = None
    ds_name = "30G971558AB"
    for a in sys.argv[1:]:
        if a.startswith("--parts="):
            only = [x.strip() for x in a.split("=", 1)[1].split(",") if x.strip()]
        if a.startswith("--ds="):
            ds_name = a.split("=", 1)[1].strip()
    if only:
        rows = [r for r in rows if r[0] in only]
    print(f"模块 {mod}：{len(rows)} 个导线件", flush=True)
    for p, q, i in rows:
        print(f"   {p}  用量={q}m  IMDS={i}", flush=True)

    results = []
    t_all = time.time()
    for p, q, i in rows:
        cmd = [sys.executable, "run_guarded.py", "--part", p, "--imds", i, "--len", q,
               "--ds", ds_name]
        if dry:
            cmd.append("--dry")
        print(f"\n=== {p} ({q}m) ===", flush=True)
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=300)
        tail = [x for x in (r.stdout or "").strip().split("\n") if x.strip()][-3:]
        for x in tail:
            print("   ", x, flush=True)
        ok, last = parse_result(p)
        if not ok and "faces/error" in (r.stdout or "") + "":   # 极少见，先兜一下
            pass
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
                ok, last = parse_result(p)
        dur = time.time() - t0
        results.append({"part": p, "len": q, "imds": i, "dur": round(dur, 1),
                        "ok": bool(ok), "steps": parse_timing(f"_timing_{p}.txt"),
                        "weight": (last or {}).get("sel"), "rows": (last or {}).get("rows")})
        if not ok:
            print(f"!! {p} 未完成，停止批次", flush=True)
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
