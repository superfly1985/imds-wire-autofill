"""导入路由:Excel 上传入库(web 按钮) + 批次查询。

邮件通道约定:轮询到 Excel 附件经特征识别后,后端直接调用
services.importer.run_import(source="email"),不走 HTTP;见 importer 模块注释。
"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequireAdmin
from app.core.db import get_db
from app.models import ImportBatch
from app.services.importer import run_import

router = APIRouter(prefix="/api/import", tags=["import"])

MAX_UPLOAD_BYTES = 32 * 1024 * 1024  # 32MB


@router.post("")
async def upload_import(
    admin: RequireAdmin,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """上传 Excel 直接入库(清洗管道内置,无预览步骤);admin only。

    首次使用前先以 admin 身份传两份真实 Excel;后续重复导入按业务键 upsert。
    """
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="空文件")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 32MB 上限")
    name = file.filename or "upload.xlsx"
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=422, detail="仅支持 .xlsx/.xlsm")
    try:
        return run_import(db, data, name, source="web", uploaded_by=admin.username)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"解析失败: {exc}") from exc


@router.get("/batches")
def list_batches(admin: RequireAdmin, db: Session = Depends(get_db)):
    items = db.execute(
        select(ImportBatch).order_by(ImportBatch.id.desc()).limit(50)
    ).scalars().all()
    return {
        "items": [
            {
                "id": b.id, "filename": b.filename, "status": b.status,
                "total_rows": b.total_rows, "ok_rows": b.ok_rows,
                "warn_rows": b.warn_rows, "error_rows": b.error_rows,
                "created_at": str(b.created_at),
            }
            for b in items
        ]
    }
