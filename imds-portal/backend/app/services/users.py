"""用户服务:自注册(首位用户自动成为管理员)+ UAP 登录自动建号/绑定。"""

import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.services.passwords import hash_password
from app.services.uap import UapIdentity

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
EMPLOYEE_NUMBER_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _sanitize_username(raw: str, fallback: str) -> str:
    base = (raw or "").strip()
    if not USERNAME_RE.match(base):
        cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", base)[:64]
        base = cleaned if USERNAME_RE.match(cleaned) else fallback
    return base[:64]


def _unique_username(db: Session, base: str) -> str:
    candidate = base
    n = 0
    while db.execute(select(User).where(User.username == candidate)).scalar_one_or_none():
        n += 1
        suffix = f"_{n}"
        candidate = (base[: 64 - len(suffix)] + suffix)[:64]
        if not USERNAME_RE.match(candidate):
            candidate = f"user_{n}_{secrets.token_hex(3)}"
    return candidate


def register_user(
    db: Session,
    *,
    employee_number: str,
    name: str,
    password: str,
    email: str = "",
    username: str | None = None,
) -> User:
    """自注册:工号/姓名/密码必填,邮箱/用户名选填。首位注册用户自动 is_admin。"""
    emp = employee_number.strip()
    if not EMPLOYEE_NUMBER_RE.match(emp):
        raise ValueError("工号格式:1-32 位字母/数字/下划线/中划线")
    if db.execute(
        select(User).where(User.employee_number == emp)
    ).scalar_one_or_none():
        raise ValueError("该工号已注册")
    if not name.strip():
        raise ValueError("姓名必填")
    if email and "@" not in email:
        raise ValueError("邮箱格式不正确")

    fallback = f"user_{secrets.token_hex(4)}"
    base = _sanitize_username(username, fallback) if username else _sanitize_username(emp, fallback)
    is_first_user = db.execute(select(User.id).limit(1)).scalar_one_or_none() is None
    user = User(
        employee_number=emp,
        username=_unique_username(db, base),
        display_name=name.strip(),
        email=email.strip(),
        password_hash=hash_password(password),
        is_admin=is_first_user,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# UAP 登录:自动建最小账号策略(2026-11-28 拍板)
# 已绑 UAP(sub 命中)→ 同步资料;同工号本地账号 → 自动绑定;否则 JIT 建最小账号。
# ---------------------------------------------------------------------------


def sync_uap_profile(db: Session, user: User, identity: UapIdentity) -> User:
    """已绑定账号的重复 UAP 登录:把 UAP 侧最新资料同步到本地。"""
    changed = False
    if identity.employee_number and user.employee_number != identity.employee_number.strip():
        # 工号变更:UAP 权威;若新工号已被别的本地账号占用则保留旧工号(唯一约束兜底)
        taken = db.execute(
            select(User).where(User.employee_number == identity.employee_number.strip())
        ).scalar_one_or_none()
        if taken is None or taken.id == user.id:
            user.employee_number = identity.employee_number.strip()
            changed = True
    if identity.display_name and user.display_name != identity.display_name:
        user.display_name = identity.display_name
        changed = True
    if identity.email and not user.email:
        user.email = identity.email
        changed = True
    if changed:
        db.commit()
        db.refresh(user)
    return user


def jit_create_uap_user(db: Session, identity: UapIdentity) -> User:
    """UAP 首登自动建最小账号:UAP 身份可信,无本地密码(不可用密码登录)。"""
    fallback_emp = f"UAP-{re.sub(r'[^A-Za-z0-9_-]', '', identity.sub)[:20]}"
    emp = (identity.employee_number or fallback_emp).strip()[:32]
    # 工号撞已占用(并发/脏数据)时加后缀兜底
    if db.execute(select(User).where(User.employee_number == emp)).scalar_one_or_none():
        emp = f"{emp[:26]}-{secrets.token_hex(2)}"
    fallback = f"uap_{identity.sub[:8]}"
    base = _sanitize_username(identity.preferred_username or fallback, fallback)
    user = User(
        employee_number=emp,
        username=_unique_username(db, base),
        display_name=identity.display_name[:128],
        email=(identity.email or "").strip()[:255],
        # 随机不可用密码:UAP 用户走 UAP 登录,不给本地密码登录口子
        password_hash=hash_password(secrets.token_urlsafe(32)),
        uap_user_id=identity.sub,
        is_admin=False,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def login_or_bind_uap_user(db: Session, identity: UapIdentity) -> tuple[User, bool]:
    """UAP 登录入口:返回 (用户, 是否新建)。含自动绑定同工号本地账号。"""
    bound = db.execute(
        select(User).where(User.uap_user_id == identity.sub)
    ).scalar_one_or_none()
    if bound is not None:
        return sync_uap_profile(db, bound, identity), False

    # 同工号本地账号:自动绑定(工号唯一,UAP 侧工号即企业身份)
    match: User | None = None
    if identity.employee_number:
        match = db.execute(
            select(User).where(User.employee_number == identity.employee_number.strip())
        ).scalar_one_or_none()
    if match is not None:
        match.uap_user_id = identity.sub
        db.commit()
        return sync_uap_profile(db, match, identity), False

    return jit_create_uap_user(db, identity), True
