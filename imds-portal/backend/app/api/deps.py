"""API 依赖:会话用户鉴权 + API Key 机器鉴权。

写法约定(继承参考项目踩坑记录):
- DB 会话参数用官方教程标准形式 `db: Session = Depends(get_db)`;
  不要写 `Annotated[Session, Depends(get_db)]`,FastAPI 会拿 Session 构建响应字段而报错。
- 用户对象依赖用 `Annotated[User | None, Depends(...)]`(官方 full-stack 模板形式)。
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import User
from app.services.apikeys import require_api_key
from app.services.session import SESSION_COOKIE, read_session_token


def get_current_user_optional(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    uid = read_session_token(request.cookies.get(SESSION_COOKIE))
    if uid is None:
        return None
    user = db.get(User, uid)
    if user is None or not user.is_active:
        return None
    return user


CurrentUser = Annotated[User | None, Depends(get_current_user_optional)]


def _require_user(user: CurrentUser) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "login required")
    return user


RequireUser = Annotated[User, Depends(_require_user)]


def _require_admin(user: RequireUser) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "administrator required")
    return user


RequireAdmin = Annotated[User, Depends(_require_admin)]

# 机器接入依赖:后续 API 端点用它放行 Skill 调用
RequireApiKey = Annotated[object, Depends(require_api_key)]
