"""API Key:Skill / 自动化脚本机器接入,独立于用户会话。"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))  # 用途标注,如 "imds-skill"
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # sha256 hex
    # 明文入库供台账随时复制查看(自建系统接受该取舍,同参考项目 2026-11-18 拍板)
    key_plain: Mapped[str] = mapped_column(String(64), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
