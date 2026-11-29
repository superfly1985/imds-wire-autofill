"""测试夹具:整个 pytest 进程共用一块临时库。

坑(实测两个,都踩过):
  1. app.core.db 的 engine 是模块级单例,import 时就按当时的 DATABASE_URL 建好;
     用例里 monkeypatch.setenv 换不来它 —— 必须显式 dispose + 重建 + 重绑 SessionLocal;
  2. get_settings 是 lru_cache 的:不清缓存,重建的 engine 拿到的还是上一块库的路径。

既有用例(test_mail/test_models_smoke)按「进程内共享同一临时库、各用例用不同主键」写,
所以这里用 session 级夹具统一重建一次,而不是每用例换库。
"""

import os
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker


@pytest.fixture(scope="session", autouse=True)
def shared_temp_db():
    tmp = Path(tempfile.mkdtemp())
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp / 'test.sqlite3'}"

    from app.core.config import get_settings

    get_settings.cache_clear()

    from app.core import db as db_mod

    db_mod.engine.dispose()
    db_mod.engine = db_mod.create_db_engine()
    db_mod.SessionLocal = sessionmaker(bind=db_mod.engine, autoflush=False, expire_on_commit=False)

    import app.models  # noqa: F401

    db_mod.Base.metadata.create_all(db_mod.engine)
    yield db_mod

    db_mod.engine.dispose()
    if old is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = old
    get_settings.cache_clear()


@pytest.fixture()
def isolated_db(shared_temp_db):
    """历史名字:早期想每用例一块库,实测既有用例按共享库写,统一成进程内一块。"""
    return shared_temp_db
