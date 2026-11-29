"""认证路由:本地自注册/密码登录 + UAP OIDC 登录,统一 HMAC 签名 cookie 会话。

UAP 流程(Authorization Code + S256 PKCE):
  /uap/start → 302 UAP 托管页(禁 iframe) → /uap/callback → 自动建号/绑定 → 302 前端。
UAP 登录账号策略(2026-11-28 拍板):自动建最小账号,无绑定选择页。
"""

import secrets
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, RequireUser
from app.core.config import get_settings
from app.core.db import get_db
from app.models import User
from app.services.passwords import MIN_PASSWORD_LEN, hash_password, verify_password
from app.services.session import SESSION_COOKIE, create_session_token
from app.services.uap import (
    UapIdentityClient,
    UapState,
    new_pkce_pair,
    sign_uap_state,
    verify_uap_state,
)
from app.services.users import login_or_bind_uap_user, register_user

router = APIRouter(prefix="/api/auth", tags=["auth"])

UAP_STATE_COOKIE = "imds_uap_state"
UAP_STATE_TTL = 600  # state cookie 有效期(秒),覆盖一次授权跳转足够


def _public_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "email": user.email,
        "employee_number": user.employee_number,
        "is_admin": user.is_admin,
    }


def _set_session_cookie(response: Response, user: User) -> None:
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(user.id),
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        max_age=settings.session_ttl_days * 86400,
        path="/",
    )


@router.get("/me")
def me(user: CurrentUser, db: Session = Depends(get_db)):
    if user is None:
        return {"user": None}
    return {"user": _public_user(user)}


class RegisterIn(BaseModel):
    employee_number: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=MIN_PASSWORD_LEN, max_length=128)
    email: str = Field(default="", max_length=255)
    username: str = Field(default="", max_length=64)


@router.post("/register", status_code=201)
def register(payload: RegisterIn, response: Response, db: Session = Depends(get_db)):
    """自注册:工号/姓名/密码必填;首位注册用户自动成为管理员。"""
    try:
        user = register_user(
            db,
            employee_number=payload.employee_number,
            name=payload.name,
            password=payload.password,
            email=payload.email,
            username=payload.username or None,
        )
    except ValueError as exc:
        code = 409 if "已注册" in str(exc) else 422
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    _set_session_cookie(response, user)
    return {"user": _public_user(user)}


class LoginIn(BaseModel):
    account: str = Field(min_length=1, max_length=64)  # 用户名或工号
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=MIN_PASSWORD_LEN, max_length=128)


class UpdateProfileIn(BaseModel):
    display_name: str = Field(default="", max_length=64)
    email: str = Field(default="", max_length=255)


@router.post("/login")
def login(payload: LoginIn, response: Response, db: Session = Depends(get_db)):
    """密码登录:账号字段接受用户名或工号。"""
    account = payload.account.strip()
    user = db.execute(select(User).where(User.username == account)).scalar_one_or_none()
    if user is None:
        user = db.execute(
            select(User).where(User.employee_number == account)
        ).scalar_one_or_none()
    if (
        user is None
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(status_code=401, detail="账号或密码不正确")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已停用")

    user.last_login_at = datetime.now(UTC)
    db.commit()
    _set_session_cookie(response, user)
    return {"user": _public_user(user)}


@router.post("/logout")
def logout(response: Response, user: CurrentUser):
    # 无状态签名 cookie:登出即清除;SameSite=Lax 已防跨站携带
    response.delete_cookie(key=SESSION_COOKIE, path="/")
    return {"ok": True, "logged_in": user is not None}


@router.post("/change-password")
def change_password(payload: ChangePasswordIn, user: RequireUser, db: Session = Depends(get_db)):
    if not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="旧密码不正确")
    user.password_hash = hash_password(payload.password)
    db.commit()
    return {"ok": True}


@router.post("/profile")
def update_profile(payload: UpdateProfileIn, user: RequireUser, db: Session = Depends(get_db)):
    """自助维护个人资料(姓名/邮箱);用户名与工号是身份标识,不开放自改。"""
    user.display_name = payload.display_name.strip()
    user.email = payload.email.strip()
    db.commit()
    return {"user": _public_user(user)}


# ---------------------------------------------------------------------------
# UAP OIDC 登录
# ---------------------------------------------------------------------------


@router.get("/uap/config")
def uap_config():
    settings = get_settings()
    return {
        "enabled": settings.uap_ready,
        "issuer": settings.uap_issuer,
        "client_id": settings.uap_client_id if settings.uap_ready else "",
    }


@router.get("/uap/start")
def uap_start(return_to: str = "/"):
    """生成 PKCE/state,签名进 HttpOnly cookie,302 跳 UAP 托管登录页。"""
    settings = get_settings()
    if not settings.uap_ready:
        raise HTTPException(status_code=503, detail="UAP login is not configured")
    if not return_to.startswith("/") or return_to.startswith("//"):
        return_to = "/"

    verifier, challenge = new_pkce_pair()
    state_token = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    state_payload = UapState(state=state_token, nonce=nonce, verifier=verifier, return_to=return_to)
    signed = sign_uap_state(
        {**state_payload.model_dump(), "exp": int(time.time()) + UAP_STATE_TTL},
        secret=settings.session_secret,
    )
    client = UapIdentityClient()
    try:
        url = client.authorize_url(state=state_token, nonce=nonce, code_challenge=challenge)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"UAP discovery failed: {exc}") from exc

    resp = Response(status_code=302)
    resp.headers["Location"] = url
    resp.set_cookie(
        key=UAP_STATE_COOKIE,
        value=signed,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        max_age=UAP_STATE_TTL,
        path="/",
    )
    return resp


@router.get("/uap/callback")
def uap_callback(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
):
    """UAP 回调:换 token → 验身份 → 已绑/同工号绑定/自动建号 → 建会话回前端。"""
    settings = get_settings()
    if not settings.uap_ready:
        raise HTTPException(status_code=503, detail="UAP login is not configured")
    if error:
        detail = error_description or error
        raise HTTPException(status_code=401, detail=f"UAP login failed: {detail}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="missing code or state")

    saved = verify_uap_state(
        request.cookies.get(UAP_STATE_COOKIE), secret=settings.session_secret
    )
    if not saved or saved.get("state") != state:
        raise HTTPException(status_code=400, detail="invalid UAP state")

    client = UapIdentityClient()
    try:
        token = client.exchange_code(code=code, verifier=saved["verifier"])
        identity = client.resolve_identity(token, nonce=saved["nonce"])
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"UAP token invalid: {exc}") from exc

    user, _created = login_or_bind_uap_user(db, identity)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="account inactive")

    user.last_login_at = datetime.now(UTC)
    db.commit()

    return_to = saved.get("return_to") or "/"
    sep = "&" if "?" in return_to else "?"
    resp = Response(status_code=302)
    resp.headers["Location"] = f"{return_to}{sep}uap=success"
    _set_session_cookie(resp, user)
    resp.delete_cookie(key=UAP_STATE_COOKIE, path="/")
    return resp
