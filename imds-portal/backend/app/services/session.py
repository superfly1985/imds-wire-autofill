"""会话:HMAC 签名的无状态 cookie(uid + 过期时间),30 天。(继承参考项目实现)"""

import base64
import hashlib
import hmac
import json
import time

from app.core.config import get_settings

SESSION_COOKIE = "imds_session"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(payload_raw: bytes) -> str:
    secret = get_settings().session_secret.encode()
    return hmac.new(secret, payload_raw, hashlib.sha256).hexdigest()


def create_session_token(user_id: int) -> str:
    payload = json.dumps(
        {"uid": user_id, "exp": int(time.time()) + get_settings().session_ttl_days * 86400},
        separators=(",", ":"),
    ).encode()
    raw = _b64url(payload)
    return f"{raw}.{_sign(raw.encode())}"


def read_session_token(token: str | None) -> int | None:
    """返回 user_id;无效/过期返回 None。"""
    if not token or "." not in token:
        return None
    raw, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(_sign(raw.encode()), sig):
        return None
    try:
        pad = "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(raw + pad))
    except (ValueError, TypeError):
        return None
    if payload.get("exp", 0) < time.time():
        return None
    uid = payload.get("uid")
    return int(uid) if isinstance(uid, int) else None
