"""数据结构冒烟测试:建表 + 插入样例数据 + 关联查询 + 约束验证。

运行:cd backend && uv run pytest tests/test_models_smoke.py -v
"""

import tempfile
from pathlib import Path

import pytest
from sqlalchemy import text


@pytest.fixture()
def temp_db(monkeypatch):
    """独立临时库,不碰开发库;在首次 import app 模块前设置好环境变量。

    engine 在 app.core.db 首次 import 时创建,Settings 从 DATABASE_URL 读库路径;
    整个测试进程共用一个临时库(各测试用不同主键值,互不冲突)。
    """
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp / 'test.sqlite3'}")

    import app.models  # noqa: F401
    from app.core import db as db_mod

    db_mod.Base.metadata.create_all(db_mod.engine)
    yield db_mod
    db_mod.engine.dispose()


def _fresh_session(db_mod):
    return db_mod.SessionLocal()


def test_create_all_tables(temp_db):
    from app.core import db as db_mod

    with _fresh_session(db_mod) as s:
        tables = set(
            s.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).scalars()
        )
    expected = {
        "users", "api_keys", "projects", "modules", "bom_parts", "terminal_specs",
        "imds_flows", "status_dict", "org_codes", "cleaning_rules",
        "import_batches", "module_progress",
    }
    missing = expected - tables
    assert not missing, f"缺表: {missing}"


def test_full_chain_insert_and_query(temp_db):
    """样例数据走通全链:项目域 → 模块 → BOM → 流水 → 进度。"""
    from app.core import db as db_mod
    from app.models import (
        BomPart,
        ImdsFlow,
        Module,
        ModuleProgress,
        Project,
        StatusDict,
        derive_ref_type,
    )

    with _fresh_session(db_mod) as s:
        # 独立编码防冲突:测试进程共享同一临时库,导入集成测试可能已写 FAW-IMDS/30G971558AB
        proj = Project(code="SMOKE-DOMAIN", name="冒烟域", source_sheet="SMOKE", sort_no=1)
        s.add(proj)
        s.flush()

        m = Module(
            module_no_norm="SMOKE30G971558ZZ",
            module_no_raw="SMOKE_30G_971_558_ZZ",
            project_id=proj.id,
            name_de="LTGS.TUERSTEUERGER",
            name_cn="线束-门控",
            drawing_no="TAB016427FK",
            weight_g=36.0,
        )
        s.add(m)
        s.flush()

        p1 = BomPart(
            module_id=m.id, part_no="1K0972704C", ident=107, part_type="连接器",
            ref_type=derive_ref_type("连接器"), qty=13,
            imds_ref_main="73308220", imds_ref_ver="107",
            added_flag=True, added_version="/107",
        )
        p2 = BomPart(
            module_id=m.id, part_no="N10385003", ident=24346, part_type="导线",
            ref_type=derive_ref_type("导线"), qty=2.8,
        )
        p3 = BomPart(
            module_id=m.id, part_no="1430705332", ident=90001, part_type="胶带",
            ref_type=derive_ref_type("胶带"), qty=0.024,
        )
        s.add_all([p1, p2, p3])
        assert p2.ref_type == "weight" and p3.ref_type == "weight" and p1.ref_type == "quantity"

        f_old = ImdsFlow(
            module_id=m.id, module_no_norm="SMOKE30G971558ZZ", project_id=proj.id,
            imds_main="1542074870", imds_version="0.01", imds_raw="1542074870/0.01",
            status_std="draft", status_raw="", source="website",
            is_latest=False,
        )
        f_new = ImdsFlow(
            module_id=m.id, module_no_norm="SMOKE30G971558ZZ", project_id=proj.id,
            imds_main="1542074870", imds_version="1", is_latest=True,
            status_std="accepted", status_raw="已被接受的", source="import",
            submit_code="115184", submit_org_name="大众", submit_code_raw="115184（大众）",
            duns="554526338",
        )
        s.add_all([f_old, f_new])

        # 共享临时库:导入集成测试可能已写入该状态映射,存在即跳过
        if not s.query(StatusDict).filter_by(raw_value="已被接受的").first():
            s.add(StatusDict(raw_value="已被接受的", std_value="accepted"))
        s.add(
            ModuleProgress(
                module_id=m.id, state="进行中", parts_total=20, parts_done=6, progress_pct=30.0
            )
        )
        s.commit()

        # 关联查询:模块 → 最新流水 + BOM 统计
        got = s.query(Module).filter_by(module_no_norm="SMOKE30G971558ZZ").one()
        assert got.project.code == "SMOKE-DOMAIN"
        latest = (
            s.query(ImdsFlow)
            .filter_by(module_no_norm="SMOKE30G971558ZZ", is_latest=True)
            .one()
        )
        assert latest.status_std == "accepted" and latest.submit_org_name == "大众"
        parts = s.query(BomPart).filter_by(module_id=got.id).order_by(BomPart.id).all()
        assert [p.ref_type for p in parts] == ["quantity", "weight", "weight"]
        done = s.query(BomPart).filter_by(module_id=got.id, added_flag=True).count()
        assert done == 1
        prog = s.query(ModuleProgress).filter_by(module_id=got.id).one()
        assert prog.state == "进行中"


def test_status_dict_unique_constraint(temp_db):
    """同一原始写法(通用域)重复插入应被唯一约束拦截。"""
    from sqlalchemy import delete
    from sqlalchemy.exc import IntegrityError

    from app.core import db as db_mod
    from app.models import StatusDict

    with _fresh_session(db_mod) as s:
        # 测试共享同一临时库:先清掉其他用例可能写入的同值行
        s.execute(delete(StatusDict).where(StatusDict.raw_value == "已被接受的"))
        s.commit()
        s.add(StatusDict(raw_value="已被接受的", std_value="accepted"))
        s.commit()
        s.add(StatusDict(raw_value="已被接受的", std_value="accepted"))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()


def test_bom_part_unique_business_key(temp_db):
    """(module_id, part_no, ident) 重复应被拦截。"""
    from sqlalchemy.exc import IntegrityError

    from app.core import db as db_mod
    from app.models import BomPart, Module

    with _fresh_session(db_mod) as s:
        m = Module(module_no_norm="T1", module_no_raw="T1")
        s.add(m)
        s.flush()
        s.add(BomPart(module_id=m.id, part_no="X1", ident=1))
        s.commit()
        s.add(BomPart(module_id=m.id, part_no="X1", ident=1))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
