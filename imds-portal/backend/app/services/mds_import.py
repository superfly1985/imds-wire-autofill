"""官网 MDS 清单导入:把 IMDS 官网「查找结果」导出的 Excel 灌进 mds_records。

文件特征(2026-11-29 实测 查找结果_MDS (3).xlsx):
    · 表头不在第 1 行(在第 2 行,且 A 列空,B 列起)→ 逐行扫描找含「ID/版本」的表头行;
    · 「ID/版本」格式 `主号 / 版本` 或 `主号/版本`,版本 0.01 = 草稿;
    · 零件/条目号带空格与 `-`(如 `8Y1 974 143 H`),按 norm_part_no 清洗;
    · `-` 与空串都算缺失。

幂等:按 imds_main upsert——重复导入只更新事实字段;
module_no_norm 只在「新值非空」时覆盖(防止后一次导出把已登记的模块号抹掉)。
"""

import json
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ImportBatch, MdsRecord
from app.services.cleaning import norm_part_no, parse_imds_no

_MISSING = {"-", "", None}


def _clean(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return "" if s in _MISSING else s


def _date(v) -> tuple[date | None, str]:
    """官网导出的日期可能是 datetime/date 或文本;解析失败保留原文。"""
    s = _clean(v)
    if not s:
        return None, ""
    if isinstance(v, datetime):
        return v.date(), s
    if isinstance(v, date):
        return v, s
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt).date(), s
        except ValueError:
            continue
    return None, s


# 表头 → 字段(按官网导出的实际列名;匹配时去空白后精确比)
HEADER_MAP = {
    "类型": "mds_type",
    "命名": "name",
    "零件/条目号": "part_no",
    "ID/版本": "_id_version",
    "供应商": "supplier",
    "最近的状态变动": "status_change_raw",
    "已接受的注册请求": "accepted_reg",
    "第一次请求日期": "first_request",
    "最后提交日期": "last_submit",
    "SCIP 编号": "scip_no",
    "SCIP提交编号": "scip_sub_no",
    "SCIP 提交编号": "scip_sub_no",
    "欧盟生产": "eu_produced",
    "需要SVHC安全使用说明": "svhc_needed",
}


def _find_header(rows: list[tuple]) -> tuple[int, dict[str, int]]:
    """返回 (表头行下标, 字段→列号)。找不到含「ID/版本」的行时报错。"""
    for i, row in enumerate(rows[:6]):
        cells = [str(c).strip() if c is not None else "" for c in row]
        cols: dict[str, int] = {}
        for j, h in enumerate(cells):
            key = HEADER_MAP.get(h) or HEADER_MAP.get(h.replace(" ", ""))
            if key and key not in cols:
                cols[key] = j
        if "_id_version" in cols:
            return i, cols
    raise ValueError("找不到表头行(需包含「ID/版本」列)——确认导出的是官网查找结果清单")


def run_mds_import(db: Session, file_bytes: bytes, filename: str, *, source: str = "web") -> dict:
    # 不能用 read_only:IMDS 官网导出的 xlsx「维度」记录是坏的(max_row=1),
    # read_only 模式按维度裁剪,会只读到 1 行。数据量小(几百行),整表载入。
    wb = load_workbook(BytesIO(file_bytes), data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = [r for r in ws.iter_rows(values_only=True)]
    header_idx, cols = _find_header(rows)

    inserted = updated = skipped = 0
    orphans: list[str] = []
    warns: list[str] = []
    recs: dict[str, MdsRecord] = {}
    # 同一文件内同主号多行(如 1516664355 草稿0.01+正式1):必须命中本地缓存走 update,
    # 否则 add 未 flush 时第二次 select 查库查不到 → 走 insert → 唯一约束爆 IntegrityError。
    seen: dict[str, MdsRecord] = {}
    dup_in_file = 0

    for row_no, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if row is None or all(v is None or str(v).strip() in _MISSING for v in row):
            continue
        raw_id = _clean(row[cols["_id_version"]]) if "_id_version" in cols else ""
        main, version, warn = parse_imds_no(raw_id)
        if not main or not main.isdigit():
            # 官网主号一定是纯数字;「不是号码」这类脏值直接拒收,不能当主号落库
            skipped += 1
            if len(warns) < 50:
                warns.append(f"r{row_no}: ID/版本 解析失败({raw_id!r})")
            continue
        if warn and len(warns) < 50:
            warns.append(f"r{row_no}: {warn}")

        rec = seen.get(main)
        if rec is None:
            rec = db.execute(select(MdsRecord).where(MdsRecord.imds_main == main)).scalar_one_or_none()
        if rec is None:
            rec = MdsRecord(imds_main=main)
            db.add(rec)
            inserted += 1
        else:
            updated += 1
            if main in seen:
                dup_in_file += 1
        seen[main] = rec
        rec.imds_version = version
        rec.mds_type = _clean(row[cols["mds_type"]]) if "mds_type" in cols else rec.mds_type
        rec.name = _clean(row[cols["name"]]) if "name" in cols else rec.name
        raw_pn = _clean(row[cols["part_no"]]) if "part_no" in cols else ""
        rec.part_no_raw = raw_pn
        rec.part_no = norm_part_no(raw_pn)
        def pick(fld, _row=row):        # 默认参数绑定当前行,避免闭包捕获循环变量(B023)
            i = cols.get(fld)
            return _clean(_row[i]) if i is not None else None

        def pick_str(fld, keep, _row=row):
            v = pick(fld, _row)
            return v if v else keep

        rec.supplier = pick_str("supplier", rec.supplier)
        rec.status_change_raw = pick_str("status_change_raw", rec.status_change_raw)
        rec.accepted_reg = pick_str("accepted_reg", rec.accepted_reg)
        rec.first_request_date, rec.first_request_raw = _date(pick("first_request"))
        rec.last_submit_date, rec.last_submit_raw = _date(pick("last_submit"))
        rec.scip_no = pick_str("scip_no", rec.scip_no)
        rec.scip_sub_no = pick_str("scip_sub_no", rec.scip_sub_no)
        rec.eu_produced = pick_str("eu_produced", rec.eu_produced)
        rec.svhc_needed = pick_str("svhc_needed", rec.svhc_needed)
        rec.source_file = filename[:255]
        recs[main] = rec

    db.flush()

    # ---- 冲突标记:同一零件号(非空)对应多条 MDS → 全组置位 ----
    by_part: dict[str, set[str]] = {}
    for main, rec in recs.items():
        if rec.part_no:
            by_part.setdefault(rec.part_no, set()).add(main)
    dup_parts = {pn for pn, mains in by_part.items() if len(mains) > 1}

    # ---- 孤儿(没有登记模块号的)统计在提交前收集 ----
    all_recs = db.execute(select(MdsRecord)).scalars().all()
    orphan_list = [r for r in all_recs if not r.module_no_norm]
    orphans = [f"{r.imds_main}/{r.imds_version or '?'} {r.name or '(无命名)'}" for r in orphan_list]
    for r in all_recs:
        r.conflict_part_multi = r.part_no in dup_parts

    batch = ImportBatch(
        filename=filename[:255],
        sheet_name="mds_export",
        project_code="mds",
        status="confirmed",
        total_rows=inserted + updated + skipped,
        ok_rows=inserted + updated,
        warn_rows=len(warns),
        error_rows=skipped,
        report_json=json.dumps(
            {
                "source": source,
                "kind": "mds_export",
                "inserted": inserted,
                "updated": updated,
                "dup_in_file": dup_in_file,
                "skipped": skipped,
                "part_dup_groups": len(dup_parts),
                "orphan_no_module": len(orphan_list),
                "warnings": warns,
            },
            ensure_ascii=False,
        ),
        confirmed_at=datetime.now().isoformat(timespec="seconds"),
    )
    db.add(batch)
    db.commit()

    return {
        "batch_id": batch.id,
        "filename": filename,
        "inserted": inserted,
        "updated": updated,
        "dup_in_file": dup_in_file,
        "skipped": skipped,
        "part_dup_groups": sorted(dup_parts),
        "orphans": orphans,
        "warnings": warns,
    }
