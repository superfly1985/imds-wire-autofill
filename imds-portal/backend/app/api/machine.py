"""机器接入接口(API Key):给浏览器自动化脚本取「已清洗」的 BOM 数据,并回写完成标记。

为什么要有这一层(2026-11-29 教训):
    自动化脚本原来直接读 Excel,拿到的是**原始写法**——零件号 `N 107 074 01 `(带空格)、
    IMDS 号 `73308220 / 107`(带空格)、`1430705332/ 1`(斜杠前后空格)。
    这些脏值一旦参与命名/搜索,树里的节点名、查询条件就全跟着脏。
    清洗规则已在导入管道里落地(module_no_norm / part_no / imds_ref_main),脚本不该再重复实现一遍,
    更不该绕过它去读 Excel —— 所以统一从本接口取清洗后的字段。

约定:
    · 认证:X-API-Key 头(与 /api/system/whoami-machine 同一套)
    · 只读为主;唯一的写是回写「这个零件已在官网挂好」的标记,便于 Portal 显示进度
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequireApiKey
from app.core.db import get_db
from app.models import BomPart, MdsRecord, Module

router = APIRouter(prefix="/api/machine", tags=["machine"])


def _part_dict(p: BomPart) -> dict:
    return {
        "id": p.id,
        "ident": p.ident,
        # 清洗后:去空格/下划线(命名、搜索都用这个)
        "part_no": p.part_no,
        "part_no_raw": p.part_no_raw,
        "part_type": p.part_type,
        # quantity=按数量引用(端子/连接器/卡钉/扎带) / weight=按长度引用(导线/胶带,单位米)
        "ref_type": p.ref_type,
        "qty": p.qty,
        "wire_gauge": p.wire_gauge,
        "ckd_lc": p.ckd_lc,
        "supplier": p.supplier,
        "bmg": p.bmg,
        # 清洗后:只留主号(搜索用主号,版本号仅参考——BOM 版本会过时)
        "imds_main": p.imds_ref_main,
        "imds_version": p.imds_ref_ver,
        "imds_raw": p.imds_ref_raw,
        "elv_no": p.elv_no,
        "report_date": p.report_date.isoformat() if p.report_date else None,
        "main_material": p.main_material,
        "test_org": p.test_org,
        "added_flag": p.added_flag,
        "added_version": p.added_version,
        "added_imds_main": p.added_imds_main,
        "added_at": p.added_at,
    }


def _get_module(db: Session, module_no: str) -> Module:
    key = module_no.replace("_", "").replace(" ", "").upper()
    m = db.execute(select(Module).where(Module.module_no_norm == key)).scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail=f"module not found: {module_no}")
    return m


@router.get("/modules")
def list_modules(
    key: RequireApiKey,
    q: str = "",
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """按模块号模糊查(用于批量脚本挑选模块)。"""
    stmt = select(Module).order_by(Module.module_no_norm).limit(limit)
    if q.strip():
        stmt = select(Module).where(Module.module_no_norm.contains(q.strip().upper())).order_by(
            Module.module_no_norm
        ).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "module_no": m.module_no_norm,
                "module_no_raw": m.module_no_raw,
                "name_de": m.name_de,
                "name_cn": m.name_cn,
                "project": getattr(m.project, "code", "") if m.project else "",
            }
            for m in rows
        ],
    }


@router.get("/modules/{module_no}")
def get_module(module_no: str, key: RequireApiKey, db: Session = Depends(get_db)):
    m = _get_module(db, module_no)
    parts = db.execute(select(BomPart).where(BomPart.module_id == m.id)).scalars().all()
    return {
        "module_no": m.module_no_norm,
        "module_no_raw": m.module_no_raw,
        "name_de": m.name_de,
        "name_cn": m.name_cn,
        "drawing_no": m.drawing_no,
        "weight_g": m.weight_g,
        "project": getattr(m.project, "code", "") if m.project else "",
        "parts_total": len(parts),
        "parts_added": sum(1 for p in parts if p.added_flag),
    }


@router.get("/modules/{module_no}/parts")
def get_parts(module_no: str, key: RequireApiKey, db: Session = Depends(get_db)):
    """模块下全部零件(清洗后字段)。脚本按 part_type 分流:
    导线/胶带 → ref_type=weight,按长度(m)算克重;
    端子/连接器/卡钉/扎带 → ref_type=quantity,按数量引用。
    """
    m = _get_module(db, module_no)
    parts = (
        db.execute(select(BomPart).where(BomPart.module_id == m.id).order_by(BomPart.ident))
        .scalars()
        .all()
    )
    return {
        "module_no": m.module_no_norm,
        "name_de": m.name_de,
        "total": len(parts),
        "items": [_part_dict(p) for p in parts],
    }


class AddedPayload(BaseModel):
    added: bool = True
    imds_main: str | None = None
    version: str | None = None


@router.patch("/parts/{part_id}")
def mark_part(
    part_id: int, payload: AddedPayload, key: RequireApiKey, db: Session = Depends(get_db)
):
    """回写「零件已在官网挂好」——脚本跑成功后调用,Portal 的进度条就不用人工维护。"""
    p = db.get(BomPart, part_id)
    if p is None:
        raise HTTPException(status_code=404, detail="part not found")
    p.added_flag = payload.added
    if payload.added:
        p.added_version = payload.version or p.imds_ref_ver
        p.added_imds_main = payload.imds_main or p.imds_ref_main
        p.added_at = datetime.now(UTC).isoformat(timespec="seconds")
    else:
        p.added_version = None
        p.added_imds_main = None
        p.added_at = None
    db.commit()
    return _part_dict(p)


# ---------------------------------------------------------------------------
# MDS 登记事实表(官网维度,imds_main 唯一):重复/孤儿检测 + 导入
# 背景:模块号会重复、会缺失,跟踪的唯一可靠键是 IMDS 主号。
# ---------------------------------------------------------------------------


def _mds_dict(r: MdsRecord) -> dict:
    return {
        "id": r.id,
        "imds_main": r.imds_main,
        "imds_version": r.imds_version,
        "mds_type": r.mds_type,
        "name": r.name,
        "part_no": r.part_no,
        "supplier": r.supplier,
        "status_change_raw": r.status_change_raw,
        "first_request_date": r.first_request_date.isoformat() if r.first_request_date else None,
        "last_submit_date": r.last_submit_date.isoformat() if r.last_submit_date else None,
        "scip_no": r.scip_no,
        "module_no_norm": r.module_no_norm,
        "conflict_part_multi": r.conflict_part_multi,
        "source_file": r.source_file,
    }


@router.get("/mds/orphans")
def mds_orphans(key: RequireApiKey, db: Session = Depends(get_db)):
    """官网有、但没登记模块号的 MDS(如 Component_1542316298/0.01 孤儿草稿)。"""
    rows = (
        db.execute(select(MdsRecord).where(MdsRecord.module_no_norm == "").order_by(MdsRecord.id))
        .scalars()
        .all()
    )
    return {"total": len(rows), "items": [_mds_dict(r) for r in rows]}


@router.get("/mds/part-duplicates")
def mds_part_duplicates(key: RequireApiKey, db: Session = Depends(get_db)):
    """同一零件号对应多条 MDS 的分组(多人重复登记/命名漂移)。"""
    stmt = select(MdsRecord).where(MdsRecord.part_no != "")
    rows = db.execute(stmt.order_by(MdsRecord.part_no, MdsRecord.imds_main)).scalars().all()
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r.part_no, []).append(r)
    dup = {
        pn: [_mds_dict(r) for r in items]
        for pn, items in groups.items()
        if len({r.imds_main for r in items}) > 1
    }
    return {"total": len(dup), "groups": dup}


@router.get("/mds/lookup")
def mds_lookup(mains: str, key: RequireApiKey, db: Session = Depends(get_db)):
    """按主号批量查 MDS 命名/零件号——批量脚本拿官网树行文本对账用。

    论个件的引用行文本是 `Nˣ命名`(如 `13ˣASM TERM F MTS`),不含零件号;
    脚本把 BOM 的 imds_main 换成 name 才能和树行对上。
    """
    ms = [m.strip() for m in mains.split(",") if m.strip().isdigit()]
    if not ms:
        return {"items": []}
    rows = db.execute(select(MdsRecord).where(MdsRecord.imds_main.in_(ms))).scalars().all()
    return {
        "items": [
            {"imds_main": r.imds_main, "name": r.name, "part_no": r.part_no}
            for r in rows
        ]
    }


@router.post("/mds/import")
async def mds_import(
    key: RequireApiKey,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """上传官网导出的「查找结果_MDS*.xlsx」,按 imds_main 幂等 upsert。"""
    from app.services.mds_import import run_mds_import

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    try:
        fname = file.filename or "mds.xlsx"
        return run_mds_import(db, data, fname, source="machine")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
