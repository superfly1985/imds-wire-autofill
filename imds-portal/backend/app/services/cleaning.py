"""清洗管道:纯函数,无 DB 依赖(设计文档 4.2,规则表驱动落库但逻辑在此)。

每条规则返回 (清洗值, 警告|None);警告不阻断,错误由调用方决定拒收行。
依据《参考数据/Excel结构分析.md》实测画像。
"""

import re
from datetime import date, datetime

# ---------------------------------------------------------------------------
# 规则 1:模块号规范化 —— 去 `_`/空格、大写(30G_971_558_AB → 30G971558AB)
# ---------------------------------------------------------------------------


def norm_module_no(raw: str | None) -> str:
    return re.sub(r"[\s_]+", "", str(raw or "")).upper()


# ---------------------------------------------------------------------------
# 规则 2:零件号规范化 —— 去空格/`_`(N 105 116 01 → N10511601)
# ---------------------------------------------------------------------------


def norm_part_no(raw: str | None) -> str:
    return re.sub(r"[\s_]+", "", str(raw or ""))


# ---------------------------------------------------------------------------
# 规则 3:IMDS 号规范化 —— 去空格,按 `/` 拆 主号+版本;纯数字→版本 NULL;
# 版本 0.01 = 编辑中未提交(draft)
# ---------------------------------------------------------------------------


def parse_imds_no(raw: str | None) -> tuple[str, str | None, str | None]:
    """返回 (主号, 版本, 警告)。主号为空 = 该行拒收。"""
    text = str(raw or "").strip()
    if not text:
        return "", None, None
    normalized = re.sub(r"\s+", "", text)
    if "/" in normalized:
        main, _, ver = normalized.partition("/")
        return main, ver or None, None
    if normalized.isdigit():
        # 纯数字:版本号被 Excel 数值化吞掉(实测 30 行)
        return normalized, None, "IMDS 纯数字缺版本"
    return normalized, None, None


def imds_version_sort_key(version: str | None) -> tuple[int, str]:
    """版本排序键:数字版本按数值比,其余按字典序垫底;NULL 最旧。"""
    if not version:
        return (0, "")
    try:
        return (1, f"{float(version):012.3f}")
    except ValueError:
        return (0, version)


# ---------------------------------------------------------------------------
# 规则 4:日期解析 —— dd.mm.yyyy / yyyy.mm.dd / yyyy.m.d;未来日期→警告
# ---------------------------------------------------------------------------

_DATE_FORMATS = ("%d.%m.%Y", "%Y.%m.%d", "%Y.%m.%d")


def parse_date_multi(raw: object) -> tuple[date | None, str | None]:
    """返回 (日期, 警告)。raw 可能已是 datetime(openpyxl 数字单元格)。"""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, None
    if isinstance(raw, datetime):
        d = raw.date()
    elif isinstance(raw, date):
        d = raw
    else:
        text = str(raw).strip()
        parsed: date | None = None
        for fmt in _DATE_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt).date()
                break
            except ValueError:
                continue
        if parsed is None:
            return None, f"日期无法解析: {text}"
        d = parsed
    if d > date.today():
        return d, f"未来日期(疑似占位): {d.isoformat()}"
    return d, None


# ---------------------------------------------------------------------------
# 规则 5:状态映射 —— status_dict 查表;未命中返回原串由调用方落候选行
# ---------------------------------------------------------------------------


def map_status(raw: str | None, mapping: dict[str, str]) -> tuple[str, str | None]:
    text = str(raw or "").strip()
    if not text:
        return "", None
    std = mapping.get(text)
    if std:
        return std, None
    return "", f"状态未命中映射: {text}"


# ---------------------------------------------------------------------------
# 规则 6:重量数值化 —— 剥 `g`/`(g)`;双值取首值;N/A→NULL
# ---------------------------------------------------------------------------


def parse_weight(raw: object) -> tuple[float | None, str | None]:
    """返回 (克数, 警告)。`6356g/6331g` 取首值;`62 (g)`/`CU: 454 (g)` 剥前缀单位。"""
    if raw is None:
        return None, None
    if isinstance(raw, (int, float)):
        return float(raw), None
    text = str(raw).strip()
    if not text or text.upper() == "N/A":
        return None, None
    m = re.search(r"(\d+(?:\.\d+)?)", text.replace(",", ""))
    if m is None:
        return None, f"重量无法解析: {text}"
    value = float(m.group(1))
    warn = None
    if "/" in text:  # 双值:左右舵两版本
        warn = f"重量双值取首值: {text}"
    return value, warn


# ---------------------------------------------------------------------------
# 规则 8:提交code 拆分 —— 数字=编码,中文/字母=名称;全角括号→半角
# ---------------------------------------------------------------------------


def split_submit_code(raw: object) -> tuple[str, str]:
    """返回 (编码, 名称)。`115184（大众）`→(115184, 大众);纯数字→(数字, '')。"""
    text = str(raw or "").strip().replace("（", "(").replace("）", ")")
    if not text:
        return "", ""
    m = re.match(r"^\s*([A-Za-z0-9_.-]+)\s*(?:\(([^)]*)\))?\s*$", text)
    if m:
        return m.group(1), (m.group(2) or "").strip()
    # 无法识别的结构:整串进编码位由调用方决定
    return text, ""


def norm_vehicle_type(raw: object) -> str:
    """车型大小写规范化:EQ5-Seat → EQ5-SEAT(实测 PPE 大小写不一致)。"""
    return str(raw or "").strip().upper()
