# -*- coding: utf-8 -*-
"""_t_common.py —— batch_common 纯逻辑自检（不打官网，只测匹配/对账/台账）。"""
import json
import os
import tempfile

from batch_common import (
    ZERO_PREFIX, QTY_PREFIX, classify_tree_rows, load_ledger, reconcile,
    row_matches, save_ledger,
)

fails = []


def check(name, cond):
    print(("  OK " if cond else "  FAIL ") + name)
    if not cond:
        fails.append(name)


# ---- 前缀识别 ----
check("qty前缀 13ˣASM", bool(QTY_PREFIX.match("13ˣASM TERM F MTS")))
check("qty前缀 1xClip", bool(QTY_PREFIX.match("1xClip")))
check("qty前缀 3 x N 107 074 01", bool(QTY_PREFIX.match("3 x N 107 074 01")))
check("qty前缀 2.5×PVC", bool(QTY_PREFIX.match("2.5×PVC-Tape")))
check("zero前缀 0ˣASM", bool(ZERO_PREFIX.match("0ˣN 107 074 01 Tape")))
check("zero不误伤 13ˣ", not ZERO_PREFIX.match("13ˣASM"))
check("非数量行 0.0gFLRY 不算 zero", not ZERO_PREFIX.match("0.0gFLRY0.35A/T105(4.3g/m)"))

# ---- row_matches ----
check("自建节点按零件号(带空格点)", row_matches("N 103 188.01 Wire", "N10318801", ""))
check("引用行按命名", row_matches("13ˣASM TERM F MTS", "1911000", "ASM TERM F MTS"))
check("引用行命名空格压缩", row_matches("13ˣASM  TERM  F MTS", "1911000", "ASM TERM F MTS"))
check("半成品行也匹配", row_matches("0ˣN 107 074 01 Tape", "N10707401", ""))
check("不误配", not row_matches("0.0gFLRY0.35A/T105(4.3g/m)", "N99999999", ""))

# ---- classify_tree_rows ----
rows = ["0.0gFLRY0.35A/T105(4.3g/m)", "13ˣASM TERM F MTS", "0ˣN 107 074 01 Tape",
        "N 107 074 01 Tape", "0ˣASM TERM F MTS"]
m, z = classify_tree_rows(rows, "N10707401", "")
check("胶带已挂行", m == ["N 107 074 01 Tape"])
check("胶带半成品行", z == ["0ˣN 107 074 01 Tape"])
m2, z2 = classify_tree_rows(rows, "1911000", "ASM TERM F MTS")
check("端子已挂(数量13)", m2 == ["13ˣASM TERM F MTS"])
check("端子半成品(数量0)", z2 == ["0ˣASM TERM F MTS"])

# ---- 台账原子写 ----
tmp = os.path.join(tempfile.gettempdir(), "_t_ledger.json")
save_ledger(tmp, {"a|1": {"qty": "3"}})
check("台账写读回", load_ledger(tmp) == {"a|1": {"qty": "3"}})
os.remove(tmp)

# ---- reconcile 各状态（names 查询走真 Portal，mains 用库里没有的号→空映射） ----
items = [
    {"part": "P1", "ident": "100", "imds_main": "9991110001", "added_flag": True, "id": 11},
    {"part": "P2", "ident": "200", "imds_main": "9991110002", "added_flag": False, "id": 12},
    {"part": "P3", "ident": "300", "imds_main": "9991110003", "added_flag": False, "id": 13},
    {"part": "P4", "ident": "400", "imds_main": "9991110004", "added_flag": False, "id": 14},
]
ledger = {"M|200": {"qty": "3"}}
snap = {"login": False, "editor": True, "tab": "成分", "dirty": False, "rows": 9,
        "confirm_dialog": False, "faces_error": False,
        "row_texts": ["根", "1ˣP4 X", "0ˣP3 X"]}
rep = reconcile(items, ledger, snap, "M")
st = {x["part"]: x["status"] for x in rep["items"]}
check("done_portal_only", st["P1"] == "done_portal_only")
check("done_ledger_only", st["P2"] == "done_ledger_only")
check("suspect_half(树里0ˣ)", st["P3"] == "suspect_half")
check("tree_matched(树里已挂)", st["P4"] == "tree_matched")

# 树快照缺失 → 全按台账/Portal
rep2 = reconcile(items, ledger, None, "M")
st2 = {x["part"]: x["status"] for x in rep2["items"]}
check("无快照时 P3→todo", st2["P3"] == "todo")
check("无快照时 P4→todo", st2["P4"] == "todo")
check("无快照有告警", any("快照" in w for w in rep2["warns"]))

# 脏树/确认弹窗告警
snap3 = dict(snap, dirty=True)
rep3 = reconcile(items, ledger, snap3, "M")
check("脏树告警", any("未保存修改" in w for w in rep3["warns"]))

print("\n" + ("全部通过 ✓" if not fails else f"失败 {len(fails)}: {fails}"))
raise SystemExit(1 if fails else 0)
