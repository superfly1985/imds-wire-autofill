"""UAP OIDC 接入测试:state 签名/校验、自动建号/绑定策略、/uap/config 端点。

运行:cd backend && uv run pytest tests/test_uap.py -v
不做真实 OIDC 往返(discovery/JWKS/token 由云端连调覆盖);
本地只验证可控单元:签名票据、账号策略逻辑、路由门禁。
"""

import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def temp_db(monkeypatch):
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp / 'test.sqlite3'}")
    import app.models  # noqa: F401
    from app.core import db as db_mod

    db_mod.Base.metadata.create_all(db_mod.engine)
    yield db_mod
    db_mod.engine.dispose()


def test_state_sign_and_verify_roundtrip():
    from app.services.uap import sign_uap_state, verify_uap_state

    secret = "unit-test-secret"
    signed = sign_uap_state({"state": "s1", "verifier": "v1", "exp": 9_999_999_999}, secret=secret)
    saved = verify_uap_state(signed, secret=secret)
    assert saved is not None and saved["state"] == "s1" and saved["verifier"] == "v1"
    # 篡改签名 / 错误密钥 / 过期 → 全部拒绝
    assert verify_uap_state(signed[:-2] + "xx", secret=secret) is None
    assert verify_uap_state(signed, secret="other") is None
    assert verify_uap_state(sign_uap_state({"exp": 1}, secret=secret), secret=secret) is None
    assert verify_uap_state(None, secret=secret) is None


def test_pkce_pair_shape():
    from app.services.uap import new_pkce_pair

    verifier, challenge = new_pkce_pair()
    assert len(verifier) > 40 and len(challenge) == 43  # base64url(sha256) 无填充
    assert verifier != challenge


def test_jit_create_and_bind_policy(temp_db):
    """自动建最小账号策略:UAP 首登建号→再登同步;同工号本地账号自动绑定。"""
    from sqlalchemy import select

    from app.core import db as db_mod
    from app.models import User
    from app.services.uap import UapIdentity
    from app.services.users import login_or_bind_uap_user

    with db_mod.SessionLocal() as s:
        identity = UapIdentity(
            sub="uap-uid-0001",
            preferred_username="zhangsan",
            name="张三",
            email="zhangsan@example.com",
            employee_number="E1001",
        )
        user, created = login_or_bind_uap_user(s, identity)
        assert created is True
        assert user.uap_user_id == "uap-uid-0001"
        assert user.employee_number == "E1001"
        assert user.display_name == "张三"
        assert user.is_admin is False and user.is_active is True
        # 无本地密码:密码哈希存在但不可猜
        assert user.password_hash and user.password_hash.startswith("$2")

        # 再登:不新建,资料同步
        s.expunge_all()
        user2, created2 = login_or_bind_uap_user(s, identity)
        assert created2 is False and user2.id == user.id

        # 同工号已有本地账号(未绑 UAP)→ 自动绑定而非建号
        local = User(
            employee_number="E2002",
            username="e2002",
            display_name="李四",
            password_hash="$2b$12$legacy",
            is_active=True,
        )
        s.add(local)
        s.commit()
        identity_b = UapIdentity(sub="uap-uid-0002", name="李四", employee_number="E2002")
        s.expunge_all()
        user3, created3 = login_or_bind_uap_user(s, identity_b)
        assert created3 is False and user3.id == local.id
        got = s.execute(select(User).where(User.id == local.id)).scalar_one()
        assert got.uap_user_id == "uap-uid-0002"

        # JIT 兜底:UAP 身份无工号 → 工号回退 UAP-<sub 清洗>
        identity_c = UapIdentity(sub="ABC/def==99", name="王五")
        user4, created4 = login_or_bind_uap_user(s, identity_c)
        assert created4 is True
        assert user4.employee_number.startswith("UAP-")
        assert "/" not in user4.employee_number and "=" not in user4.employee_number


def test_uap_config_endpoint(temp_db, monkeypatch):
    """未配置 client_id 时 enabled=false;不泄露 client_id。"""
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app

    monkeypatch.delenv("UAP_CLIENT_ID", raising=False)
    monkeypatch.delenv("UAP_AUDIENCE", raising=False)
    monkeypatch.delenv("UAP_REDIRECT_URI", raising=False)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            resp = client.get("/api/auth/uap/config")
            assert resp.status_code == 200
            body = resp.json()
            assert body["enabled"] is False and body["client_id"] == ""

            # 未配置时 start/callback 必须拒绝
            assert client.get("/api/auth/uap/start").status_code == 503
            cb = client.get("/api/auth/uap/callback", params={"code": "x", "state": "y"})
            assert cb.status_code == 503
    finally:
        get_settings.cache_clear()
