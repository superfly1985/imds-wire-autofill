"""API Key 认证:sha256 哈希入库,明文只在创建时展示一次(台账可再复制)。"""

import hashlib
import secrets
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import ApiKey


def generate_api_key() -> str:
    return "isk_" + secrets.token_urlsafe(32)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def create_api_key(db: Session, name: str) -> tuple[ApiKey, str]:
    """返回 (记录, 明文 key)。"""
    raw = generate_api_key()
    record = ApiKey(name=name, key_hash=hash_api_key(raw), key_plain=raw)
    db.add(record)
    db.commit()
    db.refresh(record)
    return record, raw


def require_api_key(request: Request, db: Session = Depends(get_db)) -> ApiKey:
    header = get_settings().api_key_header
    raw = request.headers.get(header, "")
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"missing {header} header")
    key_hash = hash_api_key(raw)
    record = db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash)).scalar_one_or_none()
    if record is None or not record.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid api key")
    record.last_used_at = datetime.now(UTC)
    db.commit()
    return record
