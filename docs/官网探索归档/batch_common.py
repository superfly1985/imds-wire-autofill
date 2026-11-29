# -*- coding: utf-8 -*-
"""batch_common.py —— 批量脚本共用：Portal API 客户端 + 三方对账 + 断点台账。

2026-11-29 用户要求「任务中断的数据检查 + 断点接续」，落地为三层：

  1. 断点台账（本地 JSON）：每件成功立即落盘，重启自动跳过已完成
     —— batch_qty 原有，batch_558 补上同款。
  2. Portal 双写回写：成功后 PATCH /api/machine/parts/{id} 置 added_flag，
     Portal 不可达只告警不断批（本地台账仍是权威断点）。
  3. `--check` 三方对账（数据检查）：Portal added_flag × 本地台账 × 官网树实况
     （run_guarded --check-tree 只读快照），报告：已挂/待跑/疑似半成品/两边不一致，
     决定每件跳过还是重跑。树里已有、台账没有的件默认跳过（--force 重跑）。

数据源：默认从 Portal API 取清洗后字段（part_no/imds_main/qty/ref_type），
Portal 不可达自动回退 BOM Excel（告警）。
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORTAL = os.environ.get("IMDS_PORTAL", "https://imds.ksdch.cn")
API_KEY = os.environ.get("IMDS_API_KEY",
                         "isk_96qF5eDI1velVW86hNG6zKOdf9zVVgHMPpprPHX5S9Y")

# 论个引用行文本前缀：`13ˣASM TERM...` / `1xClip` / `3 x N 107 074 01`（官网见过的形态）
QTY_PREFIX = re.compile(r"^\d+(?:[.,]\d+)?\s*[x×ˣ]\s*", re.I)
# 疑似半成品：数量 0 的引用（保存了但没填数量，qty 模式中断的经典残局）
ZERO_PREFIX = re.compile(r"^0(?:[.,]0+)?\s*[x×ˣ]\s*", re.I)


def norm_pn(s):
    """零件号宽松比较：去空格/点/横线/下划线后大写（官网 `N 103 188.01` vs BOM `N10318801`）。"""
    return re.sub(r"[ .\-_]", "", str(s or "")).upper()


class Portal:
    """机器接入 API 客户端（标准库 urllib，无第三方依赖）。"""

    def __init__(self, base=PORTAL, key=API_KEY, timeout=15):
        self.base = base.rstrip("/")
        self.key = key
        self.timeout = timeout

    def _req(self, method, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"X-API-Key": self.key, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode())

    def try_parts(self, mod):
        """GET /modules/{mod}/parts → dict；失败返回 None（调用方回退 Excel）。"""
        try:
            return self._req("GET", f"/api/machine/modules/{mod}/parts")
        except Exception as e:
            print(f"  ! Portal 不可达（{type(e).__name__}: {str(e)[:80]}）→ 回退 BOM Excel", flush=True)
            return None

    def mark_added(self, part_id, imds_main, version):
        """PATCH 回写 added_flag；失败返回 False（只告警，不影响批次继续）。"""
        try:
            self._req("PATCH", f"/api/machine/parts/{part_id}",
                      {"added": True, "imds_main": str(imds_main), "version": str(version or "")})
            return True
        except Exception as e:
            print(f"  ! Portal 回写失败 part#{part_id}: {type(e).__name__}: {str(e)[:80]}", flush=True)
            return False

    def try_mds_names(self, mains):
        """主号批量换 MDS 命名（论个件树行文本是 `Nˣ命名`，对账要靠命名）。→ {main: name}"""
        mains = [m for m in mains if m]
        if not mains:
            return {}
        out = {}
        try:
            for i in range(0, len(mains), 60):        # URL 长度保险，分批查
                chunk = mains[i:i + 60]
                d = self._req("GET", "/api/machine/mds/lookup?mains=" + ",".join(chunk))
                for x in d.get("items", []):
                    out[str(x["imds_main"])] = x.get("name") or ""
        except Exception as e:
            print(f"  ! MDS 命名查询失败（{type(e).__name__}），论个件树对账降级为主号匹配", flush=True)
        return out


# ---------------- 断点台账 ----------------

def load_ledger(path):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            print(f"  ! 台账 {path} 损坏，按空台账处理（原文件保留不覆盖）", flush=True)
    return {}


def save_ledger(path, d):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)          # 原子替换：中断在写一半时也不会烂掉台账


# ---------------- 官网树实况 ----------------

def read_tree_snapshot(refresh=False):
    """调 run_guarded --check-tree 拿只读快照（_tree_state.json）。失败返回 None。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tree_state.json")
    if not refresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < 120:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, os.path.join(here, "run_guarded.py"), "--check-tree"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=120, cwd=here)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 120:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    print(f"  ! 树预检失败：{(r.stdout or r.stderr or '')[-200:]}", flush=True)
    return None


# ---------------- 树行匹配 ----------------

def row_matches(row_text, part, name):
    """一条树行文本是否属于这件。
    自建节点（导线/胶带）：行文本含零件号（如 `N 107 074 01 Tape`）；
    引用节点（论个）：行文本 = `Nˣ命名`，与 MDS 命名比（`13ˣASM TERM F MTS`）。
    """
    pn = norm_pn(part)
    if pn and pn in norm_pn(row_text):
        return True
    if name:
        # 树行文本内空格数不稳定（ADF 渲染），比较前双方都压缩成单空格
        body = re.sub(r"\s+", " ", QTY_PREFIX.sub("", row_text)).strip()
        nm = re.sub(r"\s+", " ", name).strip()
        if nm and (body == nm or body.startswith(nm) or nm.startswith(body)):
            return True
    return False


def classify_tree_rows(row_texts, part, name):
    """→ (matched_texts, zero_qty_texts)：已挂证据行 / 数量 0 的半成品行。"""
    matched, zero = [], []
    for t in row_texts or []:
        if row_matches(t, part, name):
            (zero if ZERO_PREFIX.match(t) else matched).append(t)
    return matched, zero


# ---------------- 三方对账 ----------------

def reconcile(items, ledger_keys, snap, mod):
    """items=Portal parts（或回退 Excel 行加 pseudo id）；返回对账报告 dict。

    每件状态：
      done_ledger+portal  两边都标完成
      done_ledger_only    台账有 Portal 没有（Portal 回写丢过/离线跑的）→ 补回写
      done_portal_only    Portal 有台账没有（网页导入另标过）→ 台账补记
      tree_matched        树里已有（台账/Portal 都没有）→ 疑似上次中断前已挂上，默认跳过
      suspect_half        树里有数量 0 的半成品行 → 需人工补数量或删除
      todo                待跑
    """
    rep = {"mod": mod, "items": [], "tree": None, "warns": []}
    if snap is None:
        rep["warns"].append("官网树快照不可得（浏览器没开？）——树维度对账跳过")
    elif snap.get("login"):
        rep["warns"].append("官网掉在登录页——树维度对账跳过；先人工登录再 --check")
    elif not snap.get("editor"):
        rep["warns"].append(f"官网不在成分编辑器（tab={snap.get('tab')!r}）——树维度对账可能不准")
    else:
        rep["tree"] = {"tab": snap.get("tab"), "dirty": snap.get("dirty"),
                       "rows": snap.get("rows"),
                       "confirm_dialog": snap.get("confirm_dialog"),
                       "faces_error": snap.get("faces_error")}
        if snap.get("faces_error"):
            rep["warns"].append("官网停在 faces/error 页——需先恢复（_recover.py）再跑")
        if snap.get("confirm_dialog"):
            rep["warns"].append("官网有未关的「您想保存修改吗」弹窗——中断残局，先人工处理")
        elif snap.get("dirty"):
            rep["warns"].append("树有未保存修改（脏=True）——上一件可能没保存成功，重跑前先人工看一眼")

    mains = [str(it.get("imds_main") or it.get("imds") or "") for it in items]
    portal = Portal()
    names = portal.try_mds_names(sorted({m.split("/")[0] for m in mains if m}))

    for it in items:
        part = it.get("part") or it.get("part_no") or ""
        ident = str(it.get("ident") or "")
        main = str(it.get("imds_main") or it.get("imds") or "").split("/")[0]
        name = names.get(main, "")
        key = f"{mod}|{ident or part}"
        in_ledger = key in ledger_keys
        in_portal = bool(it.get("added_flag"))
        matched, zero = ("", [])
        if rep["tree"] is not None:
            matched, zero = classify_tree_rows(snap.get("row_texts"), part, name)
        if zero:
            st = "suspect_half"
        elif in_ledger and in_portal:
            st = "done_both"
        elif in_ledger:
            st = "done_ledger_only"
        elif in_portal:
            st = "done_portal_only"
        elif matched:
            st = "tree_matched"
        else:
            st = "todo"
        rep["items"].append({
            "key": key, "part": part, "ident": ident, "imds_main": main, "name": name,
            "status": st, "portal_flag": in_portal, "ledger": in_ledger,
            "tree_rows": matched[:3], "zero_rows": zero[:3],
            # Portal 原始 parts 键名是 id；batch 行 dict 键名是 part_id——两者都认
            "part_id": it.get("id") if it.get("id") is not None else it.get("part_id"),
        })
    return rep


def print_report(rep):
    """人读版对账报告；返回各状态件数 dict。"""
    counts = {}
    for it in rep["items"]:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    print(f"\n==== 对账报告 {rep['mod']} ====")
    if rep["tree"]:
        t = rep["tree"]
        print(f"  官网树: tab={t['tab']!r} dirty={t['dirty']} rows={t['rows']} "
              f"确认弹窗={t['confirm_dialog']} 错误页={t['faces_error']}")
    for w in rep["warns"]:
        print(f"  ⚠ {w}")
    order = ["suspect_half", "done_ledger_only", "done_portal_only", "tree_matched",
             "done_both", "todo"]
    label = {
        "done_both": "已完成（台账+Portal 一致）",
        "done_ledger_only": "台账完成但 Portal 未标（跑批时自动补回写）",
        "done_portal_only": "Portal 已标但台账没有（跑批时自动补台账）",
        "tree_matched": "树里已有、两边未标（视为已挂，跳过；--force 重跑）",
        "suspect_half": "疑似半成品（数量 0 行）→ 人工补数量或删除，本批不碰",
        "todo": "待跑",
    }
    for st in order:
        its = [x for x in rep["items"] if x["status"] == st]
        if not its:
            continue
        print(f"\n  [{label[st]}] ×{len(its)}")
        for x in its[:12]:
            ev = f"  ← 树:{x['tree_rows'][0][:40]}" if x["tree_rows"] else (
                 f"  ← 半成品:{x['zero_rows'][0][:40]}" if x["zero_rows"] else "")
            print(f"    {x['part']:<18} ident={x['ident']:<8} IMDS={x['imds_main']}{ev}")
        if len(its) > 12:
            print(f"    … 还有 {len(its) - 12} 件")
    print(f"\n  合计 {len(rep['items'])} 件：" +
          "  ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return counts
