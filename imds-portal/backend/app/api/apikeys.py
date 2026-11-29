"""API Key 管理路由(admin only):给 Skill / 自动化脚本发钥匙。"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequireAdmin
from app.core.db import get_db
from app.models import ApiKey
from app.services.apikeys import create_api_key

router = APIRouter(prefix="/api/apikeys", tags=["apikeys"])


def _public_key(record: ApiKey) -> dict:
    return {
        "id": record.id,
        "name": record.name,
        "key_plain": record.key_plain,
        "is_active": record.is_active,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "last_used_at": record.last_used_at.isoformat() if record.last_used_at else None,
    }


@router.get("")
def list_keys(admin: RequireAdmin, db: Session = Depends(get_db)):
    records = db.execute(select(ApiKey).order_by(ApiKey.id.desc())).scalars().all()
    return {"keys": [_public_key(r) for r in records]}


class CreateKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)


@router.post("", status_code=201)
def create_key(payload: CreateKeyIn, admin: RequireAdmin, db: Session = Depends(get_db)):
    record, _raw = create_api_key(db, payload.name.strip())
    return {"key": _public_key(record)}


class UpdateKeyIn(BaseModel):
    is_active: bool


@router.patch("/{key_id}")
def update_key(
    key_id: int, payload: UpdateKeyIn, admin: RequireAdmin, db: Session = Depends(get_db)
):
    record = db.get(ApiKey, key_id)
    if record is None:
        raise HTTPException(status_code=404, detail="api key not found")
    record.is_active = payload.is_active
    db.commit()
    return {"key": _public_key(record)}
