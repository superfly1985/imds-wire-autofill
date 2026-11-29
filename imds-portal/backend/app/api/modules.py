"""模块/零件查询接口:模块管理页与零件管理页的数据源。

查询策略(务实):数据量级小(流水 ~1800 行、BOM ~425 行),最新流水与进度
整表拉取后按 module_no_norm 组装字典,Python 内过滤分页;量级上来后再优化 SQL。
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import RequireUser
from app.core.db import get_db
from app.models import BomPart, ImdsFlow, Module, ModuleProgress, Project

router = APIRouter(prefix="/api", tags=["modules"])


def _latest_flow_map(db: Session) -> dict[str, ImdsFlow]:
    """module_no_norm → 最新版本流水(is_latest 优先,缺则取 id 最大)。"""
    flows = db.execute(select(ImdsFlow)).scalars().all()
    result: dict[str, ImdsFlow] = {}
    for f in flows:
        cur = result.get(f.module_no_norm)
        if cur is None:
            result[f.module_no_norm] = f
            continue
        # is_latest 优先;同为 True/False 时取 id 大(后导入)
        if (f.is_latest, f.id) > (cur.is_latest, cur.id):
            result[f.module_no_norm] = f
    return result


def _progress_map(db: Session) -> dict[int, ModuleProgress]:
    return {p.module_id: p for p in db.execute(select(ModuleProgress)).scalars()}


def _module_row(m: Module, flow: ImdsFlow | None, prog: ModuleProgress | None) -> dict:
    return {
        "module_no": m.module_no_norm,
        "module_no_raw": m.module_no_raw,
        "project": m.project.code if m.project else "",
        "name_cn": m.name_cn,
        "name_de": m.name_de,
        "drawing_no": m.drawing_no,
        "imds_main": flow.imds_main if flow else "",
        "imds_version": flow.imds_version if flow else None,
        "date_submitted": flow.date_submitted.isoformat() if flow and flow.date_submitted else None,
        "date_approved": flow.date_approved.isoformat() if flow and flow.date_approved else None,
        "status_std": flow.status_std if flow else "",
        "status_raw": flow.status_raw if flow else "",
        "flow_source": flow.source if flow else "",
        "progress_state": prog.state if prog else "未开始",
        "parts_total": prog.parts_total if prog else 0,
        "parts_done": prog.parts_done if prog else 0,
    }


@router.get("/projects")
def list_projects(user: RequireUser, db: Session = Depends(get_db)):
    """项目域清单:筛选下拉用。"""
    projects = db.execute(select(Project).order_by(Project.sort_no, Project.id)).scalars().all()
    return {
        "items": [
            {"id": p.id, "code": p.code, "name": p.name, "is_active": p.is_active}
            for p in projects
        ]
    }


@router.get("/module-nos")
def list_module_nos(user: RequireUser, db: Session = Depends(get_db)):
    """有 BOM 零件的模块清单(零件页模块下拉专用,按零件数降序)。

    只取 bom_parts 有数据的模块——跟踪表壳模块(仅流水无 BOM)在零件页
    必然查空,不进这个集合(2026-11-28 用户拍板:零件表取零件的模块集合)。
    """
    from sqlalchemy import desc, func

    rows = db.execute(
        select(Module.module_no_norm, Module.name_cn, func.count(BomPart.id).label("parts"))
        .join(BomPart, BomPart.module_id == Module.id)
        .group_by(Module.id)
        .order_by(desc("parts"), Module.module_no_norm)
        .having(func.count(BomPart.id) > 0)
    ).all()
    return {
        "items": [
            {"module_no": r[0], "name_cn": r[1], "parts_count": r[2]}
            for r in rows
        ]
    }


@router.get("/modules")
def list_modules(
    user: RequireUser,
    db: Session = Depends(get_db),
    q: str = Query(default="", max_length=128, description="模糊搜索:模块号/中文名/德文名/图纸号"),
    project: str = Query(default="", description="项目域编码"),
    status: str = Query(default="", description="标准状态"),
    progress: str = Query(default="", description="进度状态"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    stmt = select(Module).options(joinedload(Module.project))
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Module.module_no_norm.ilike(kw),
                Module.module_no_raw.ilike(kw),
                Module.name_cn.ilike(kw),
                Module.name_de.ilike(kw),
                Module.drawing_no.ilike(kw),
            )
        )
    if project:
        stmt = stmt.join(Project, Module.project_id == Project.id).where(Project.code == project)

    modules = db.execute(stmt.order_by(Module.module_no_norm)).scalars().unique().all()
    flow_map = _latest_flow_map(db)
    prog_map = _progress_map(db)

    rows = [_module_row(m, flow_map.get(m.module_no_norm), prog_map.get(m.id)) for m in modules]

    if status:
        rows = [r for r in rows if r["status_std"] == status]
    if progress:
        rows = [r for r in rows if r["progress_state"] == progress]

    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    return {"total": total, "page": page, "page_size": page_size, "items": page_rows}


@router.get("/modules/{module_no}")
def module_detail(module_no: str, user: RequireUser, db: Session = Depends(get_db)):
    m = db.execute(
        select(Module).options(joinedload(Module.project)).where(Module.module_no_norm == module_no)
    ).scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="module not found")

    flows = (
        db.execute(
            select(ImdsFlow)
            .where(ImdsFlow.module_no_norm == module_no)
            .order_by(ImdsFlow.is_latest.desc(), ImdsFlow.id.desc())
        )
        .scalars()
        .all()
    )
    prog = db.execute(
        select(ModuleProgress).where(ModuleProgress.module_id == m.id)
    ).scalar_one_or_none()
    parts_count = db.execute(select(BomPart).where(BomPart.module_id == m.id)).scalars().all()
    added = sum(1 for p in parts_count if p.added_flag)

    row = _module_row(m, flows[0] if flows else None, prog)
    row.update(
        {
            "weight_g": m.weight_g,
            "vehicle_type": m.vehicle_type,
            "slice_vehicle_code": m.slice_vehicle_code,
            "tooling_report_no": m.tooling_report_no,
            "aem_frozen": m.aem_frozen,
            "drawing_date": m.drawing_date.isoformat() if m.drawing_date else None,
            "drawing_date_raw": m.drawing_date_raw,
            "weight_raw": m.weight_raw,
            "remark": m.remark,
            "parts_count": len(parts_count),
            "parts_added": added,
            "flows": [
                {
                    "imds_main": f.imds_main,
                    "imds_version": f.imds_version,
                    "imds_raw": f.imds_raw,
                    "project_phase": f.project_phase,
                    "weight_submitted_g": f.weight_submitted_g,
                    "weight_approved_g": f.weight_approved_g,
                    "date_submitted": f.date_submitted.isoformat() if f.date_submitted else None,
                    "date_approved": f.date_approved.isoformat() if f.date_approved else None,
                    "status_std": f.status_std,
                    "status_raw": f.status_raw,
                    "submit_code": f.submit_code,
                    "submit_org_name": f.submit_org_name,
                    "duns": f.duns,
                    "remark": f.remark,
                    "is_latest": f.is_latest,
                    "source": f.source,
                }
                for f in flows
            ],
        }
    )
    return row


@router.get("/modules/{module_no}/parts")
def module_parts(module_no: str, user: RequireUser, db: Session = Depends(get_db)):
    m = db.execute(select(Module).where(Module.module_no_norm == module_no)).scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="module not found")
    parts = (
        db.execute(select(BomPart).where(BomPart.module_id == m.id).order_by(BomPart.ident))
        .scalars()
        .all()
    )
    return {
        "total": len(parts),
        "items": [
            {
                "id": p.id,
                "ident": p.ident,
                "part_no": p.part_no,
                "part_no_raw": p.part_no_raw,
                "part_type": p.part_type,
                "ref_type": p.ref_type,
                "qty": p.qty,
                "wire_gauge": p.wire_gauge,
                "ckd_lc": p.ckd_lc,
                "supplier": p.supplier,
                "bmg": p.bmg,
                "imds_main": p.imds_ref_main,
                "imds_version": p.imds_ref_ver,
                "imds_raw": p.imds_ref_raw,
                "elv_no": p.elv_no,
                "report_date": p.report_date.isoformat() if p.report_date else None,
                "main_material": p.main_material,
                "test_org": p.test_org,
                "added_flag": p.added_flag,
                "added_version": p.added_version,
            }
            for p in parts
        ],
    }
