"""零件查询接口:零件管理页(跨模块纯列表)。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import RequireUser
from app.core.db import get_db
from app.models import BomPart, Module, Project

router = APIRouter(prefix="/api/parts", tags=["parts"])


@router.get("")
def list_parts(
    user: RequireUser,
    db: Session = Depends(get_db),
    q: str = Query(default="", max_length=128, description="模糊搜索:零件号/名称/IMDS/供应商"),
    project: str = Query(default=""),
    module_no: str = Query(default=""),
    part_type: str = Query(default=""),
    ref_type: str = Query(default="", description="quantity|weight"),
    added: str = Query(default="", description="yes|no|''(全部)"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    stmt = (
        select(BomPart, Module)
        .join(Module, BomPart.module_id == Module.id)
        .options(joinedload(BomPart.module).joinedload(Module.project))
    )
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                BomPart.part_no.ilike(kw),
                BomPart.part_no_raw.ilike(kw),
                BomPart.part_type.ilike(kw),
                BomPart.imds_ref_main.ilike(kw),
                BomPart.supplier.ilike(kw),
                BomPart.bmg.ilike(kw),
            )
        )
    if module_no:
        stmt = stmt.where(Module.module_no_norm.ilike(f"%{module_no.strip()}%"))
    if project:
        stmt = stmt.join(Project, Module.project_id == Project.id).where(Project.code == project)
    if part_type:
        stmt = stmt.where(BomPart.part_type == part_type)
    if ref_type:
        stmt = stmt.where(BomPart.ref_type == ref_type)
    if added == "yes":
        stmt = stmt.where(BomPart.added_flag.is_(True))
    elif added == "no":
        stmt = stmt.where(BomPart.added_flag.is_(False))

    pairs = db.execute(stmt.order_by(BomPart.part_no, BomPart.ident)).unique().all()
    total = len(pairs)
    start = (page - 1) * page_size
    items = []
    for part, mod in pairs[start : start + page_size]:
        proj = mod.project
        items.append(
            {
                "id": part.id,
                "module_no": mod.module_no_norm,
                "project": proj.code if proj else "",
                "ident": part.ident,
                "part_no": part.part_no,
                "part_type": part.part_type,
                "ref_type": part.ref_type,
                "qty": part.qty,
                "wire_gauge": part.wire_gauge,
                "ckd_lc": part.ckd_lc,
                "supplier": part.supplier,
                "bmg": part.bmg,
                "imds_main": part.imds_ref_main,
                "imds_version": part.imds_ref_ver,
                "added_flag": part.added_flag,
                "added_version": part.added_version,
            }
        )
    return {"total": total, "page": page, "page_size": page_size, "items": items}
