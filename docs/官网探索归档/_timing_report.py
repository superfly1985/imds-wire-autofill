# -*- coding: utf-8 -*-
"""_timing_report.py —— 汇总 _timing_*.txt：按步骤聚合导线（S*）与论个（Q*）两套流程的耗时。
用法: python _timing_report.py
"""
import glob
import os
import re
from collections import OrderedDict

WIRE = ["S0_页面", "S1_选根", "S2_建节点", "S3_命名", "S4_引用", "S5_查找",
        "S6_应用", "S7_计算", "S8_回填", "S9_保存", "S10_复核"]
QTY = ["Q0_页面", "Q1_选根", "Q2_引用弹窗", "Q5_查找", "Q6_应用", "Q8_数量", "Q9_保存", "Q10_复核"]
SCAN = WIRE + QTY


def parse(path):
    steps = OrderedDict()
    tot = None
    extra = {}
    for ln in open(path, encoding="utf-8"):
        ln = ln.rstrip("\n")
        m = re.match(r"^(\S+)\s+([\d.]+)s\s+([\d.]+)s\s+([\d.]+)s\s+(\d+)\s*$", ln)
        if m and m.group(1) in SCAN:
            steps[m.group(1)] = (float(m.group(2)), float(m.group(3)), float(m.group(4)), int(m.group(5)))
            continue
        m = re.match(r"^合计\s+([\d.]+)s\s+([\d.]+)s\s+([\d.]+)s\s+(\d+)", ln)
        if m:
            tot = (float(m.group(1)), float(m.group(2)), float(m.group(3)), int(m.group(4)))
            continue
        m = re.match(r"^settle（等页面静止）：(\d+) 次 / ([\d.]+)s　轮询：(\d+) 次", ln)
        if m:
            extra = {"settle_n": int(m.group(1)), "settle_s": float(m.group(2)), "poll": int(m.group(3))}
    return steps, tot, extra


runs = []
for f in sorted(glob.glob("_timing_*.txt")):
    steps, tot, extra = parse(f)
    if not tot:
        continue
    kind = "导线" if any(k.startswith("S") for k in steps) else "论个"
    runs.append({"part": os.path.basename(f)[8:-4], "kind": kind, "steps": steps, "tot": tot, "extra": extra})

for kind, names in (("导线", WIRE), ("论个", QTY)):
    rs = [r for r in runs if r["kind"] == kind]
    if not rs:
        continue
    print(f"\n{'='*72}\n{kind}流程：{len(rs)} 次运行，平均 {sum(r['tot'][0] for r in rs)/len(rs):.1f}s/件"
          f"（最快 {min(r['tot'][0] for r in rs):.1f}s / 最慢 {max(r['tot'][0] for r in rs):.1f}s）")
    avg_tot = sum(r["tot"][0] for r in rs) / len(rs)
    print(f"{'步骤':<14}{'净耗时':>9}{'占比':>8}{'其中轮询':>10}{'其中sleep':>11}{'探测次数':>9}")
    print("-" * 72)
    for st in names:
        vals = [r["steps"].get(st) for r in rs]
        vals = [v for v in vals if v]
        if not vals:
            continue
        n = len(vals)
        a = sum(v[0] for v in vals) / n
        b = sum(v[1] for v in vals) / n
        c = sum(v[2] for v in vals) / n
        d = sum(v[3] for v in vals) / n
        print(f"{st:<14}{a:>8.2f}s{a/avg_tot*100:>7.0f}%{b:>9.2f}s{c:>10.2f}s{d:>9.0f}")
    a, b, c, d = (sum(r["tot"][i] for r in rs) / len(rs) for i in range(4))
    print("-" * 72)
    print(f"{'合计':<14}{a:>8.2f}s{'100%':>8}{b:>9.2f}s{c:>10.2f}s{d:>9.0f}")
    st_n = sum(r["extra"].get("settle_n", 0) for r in rs) / len(rs)
    st_s = sum(r["extra"].get("settle_s", 0) for r in rs) / len(rs)
    po = sum(r["extra"].get("poll", 0) for r in rs) / len(rs)
    print(f"settle：{st_n:.1f} 次 / {st_s:.1f}s（占合计 {st_s/a*100:.0f}%）　轮询：{po:.0f} 次")

print(f"\n{'='*72}\n逐件明细")
for r in sorted(runs, key=lambda x: x["tot"][0]):
    print(f"  {r['tot'][0]:>6.1f}s  {r['kind']}  {r['part']}")
