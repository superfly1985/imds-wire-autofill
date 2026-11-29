"""用户与权限管理(admin only):列表/启停/admin 切换/密码重置。

权限模型(本期):is_admin 布尔。细粒度角色(上传/取Key)后置——
权限码体系沿用参考项目模式,需求明确后加 user_permissions 表即可。
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequireAdmin
from app.core.db import get_db
from app.models import User
from app.services.passwords import MIN_PASSWORD_LEN, hash_password

router = APIRouter(prefix="/api/admin/users", tags=["admin-users"])


def _public_user(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "email": u.email,
        "employee_number": u.employee_number,
        "is_admin": u.is_admin,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
    }


@router.get("")
def list_users(admin: RequireAdmin, db: Session = Depends(get_db)):
    users = db.execute(select(User).order_by(User.id)).scalars().all()
    return {"items": [_public_user(u) for u in users]}


class UpdateUserIn(BaseModel):
    is_active: bool | None = None
    is_admin: bool | None = None


@router.patch("/{user_id}")
def update_user(
    user_id: int, payload: UpdateUserIn, admin: RequireAdmin, db: Session = Depends(get_db)
):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="user not found")
    # 防自锁:不能把自己降级/停用(系统里可能只剩这一个 admin)
    if u.id == admin.id:
        if payload.is_admin is False:
            raise HTTPException(status_code=400, detail="不能取消自己的管理员身份")
        if payload.is_active is False:
            raise HTTPException(status_code=400, detail="不能停用自己的账号")
    if payload.is_active is not None:
        u.is_active = payload.is_active
    if payload.is_admin is not None:
        u.is_admin = payload.is_admin
    db.commit()
    return {"user": _public_user(u)}


class ResetPasswordIn(BaseModel):
    password: str = Field(min_length=MIN_PASSWORD_LEN, max_length=128)


@router.post("/{user_id}/reset-password")
def reset_password(
    user_id: int, payload: ResetPasswordIn, admin: RequireAdmin, db: Session = Depends(get_db)
):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="user not found")
    u.password_hash = hash_password(payload.password)
    db.commit()
    return {"ok": True, "reset_at": datetime.now(UTC).isoformat()}
