"""机器接入接口(API Key)测试:门禁 + 清洗后字段 + 回写标记。

目的:自动化脚本不再读 Excel,改为从这里取「已清洗」的零件数据,
所以这里要守住两件事——①没 key 一律 401;②返回的 part_no / imds_main 必须是清洗后的写法。
"""

import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def client(monkeypatch):
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp / 'test.sqlite3'}")
    import app.models  # noqa: F401
    from app.core import db as db_mod

    db_mod.Base.metadata.create_all(db_mod.engine)

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from app.main import create_app
    from app.models import BomPart, Module
    from app.services.apikeys import create_api_key

    with db_mod.SessionLocal() as db:
        _, raw = create_api_key(db, "pytest")
        # 引擎在进程内是单例(多个测试共用同一 DATABASE_URL),所以夹具要幂等
        m = db.execute(
            select(Module).where(Module.module_no_norm == "ZZMACHINE01")
        ).scalar_one_or_none()
        if m is None:
            m = Module(
                module_no_norm="ZZMACHINE01",
                module_no_raw="ZZ_MACHINE_01",
                name_de="LTGS.TUERSTEUERGER",
            )
            db.add(m)
            db.commit()
            db.refresh(m)
        if db.execute(select(BomPart).where(BomPart.module_id == m.id)).first():
            yield TestClient(create_app()), raw
            return
        db.add(
            BomPart(
                module_id=m.id,
                part_no="N10707401",
                part_no_raw="N 107 074 01 ",
                ident=1054932,
                part_type="胶带",
                ref_type="weight",
                qty=0.003,
                imds_ref_main="1430705332",
                imds_ref_ver="1",
                imds_ref_raw="1430705332/ 1",
            )
        )
        db.add(
            BomPart(
                module_id=m.id,
                part_no="N90764701",
                part_no_raw="N 907 647 01 ",
                ident=1911,
                part_type="端子",
                ref_type="quantity",
                qty=13,
                imds_ref_main="73308220",
                imds_ref_ver="107",
                imds_ref_raw="73308220 / 107",
            )
        )
        db.commit()
    yield TestClient(create_app()), raw
    db_mod.engine.dispose()


def test_requires_api_key(client):
    c, _ = client
    r = c.get("/api/machine/modules/ZZMACHINE01/parts")
    assert r.status_code == 401


def test_parts_are_cleaned(client):
    c, raw = client
    h = {"X-API-Key": raw}
    r = c.get("/api/machine/modules/zz_machine_01/parts", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 2
    items = {p["part_no"]: p for p in body["items"]}
    # 脏值原样保留在 *_raw 里,但主字段必须是清洗后的
    assert "N10707401" in items
    assert items["N10707401"]["imds_main"] == "1430705332"
    assert items["N10707401"]["imds_version"] == "1"
    assert items["N10707401"]["ref_type"] == "weight"
    assert items["N10707401"]["part_no_raw"] == "N 107 074 01 "
    assert items["N90764701"]["ref_type"] == "quantity"
    assert items["N90764701"]["qty"] == 13


def test_mark_added_roundtrip(client):
    c, raw = client
    h = {"X-API-Key": raw}
    pid = c.get("/api/machine/modules/ZZMACHINE01/parts", headers=h).json()["items"][0]["id"]
    r = c.patch(f"/api/machine/parts/{pid}", json={"added": True, "version": "7"}, headers=h)
    assert r.status_code == 200
    assert r.json()["added_flag"] is True
    assert r.json()["added_version"] == "7"
    mod = c.get("/api/machine/modules/ZZMACHINE01", headers=h).json()
    assert mod["parts_added"] == 1
