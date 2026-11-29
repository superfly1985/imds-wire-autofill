"""官网 MDS 清单导入 + 机器接口测试。

数据背景(2026-11-29 用户指出并实测):模块号会重复/缺失,跟踪唯一键是 IMDS 主号;
所以这里守住:①零件号/IMDS 号的清洗;②孤儿(无模块号)能落库;③同一零件号多条 MDS 置冲突标记;
④重复导入幂等、且不会把已登记的模块号抹掉。
"""

import io

import openpyxl
import pytest


@pytest.fixture()
def client(isolated_db):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services.apikeys import create_api_key

    with isolated_db.SessionLocal() as db:
        _, raw = create_api_key(db, "pytest-mds")
    return TestClient(create_app()), raw


_OCTET = "application/octet-stream"
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _row(kind, name, pn, imds, sup="-", chg="-"):
    """一行官网导出数据;后 8 列(注册请求/日期/SCIP 等)测试里都用占位 '-'。"""
    return [kind, name, pn, imds, sup, chg] + ["-"] * 8


def _export_file(rows: list[list[object]]) -> bytes:
    """构造一份「官网导出」形状的 xlsx:表头在第 2 行、B 列起。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "导出"
    ws.append([])  # 第 1 行:占位空行
    ws.append([""] + [
        "类型", "命名", "零件/条目号", "ID/版本", "供应商", "最近的状态变动",
        "已接受的注册请求", "第一次请求日期", "最后提交日期", "SCIP 编号", "SCIP提交编号",
        "欧盟生产", "需要SVHC安全使用说明",
    ])
    for r in rows:
        ws.append([""] + list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_cleaning_orphan_and_conflict(client):
    c, key = client
    data = _export_file([
        # 脏零件号带空格、IMDS 带斜杠空格、模块号没有列(导出里本来就没有)→ 孤儿
        _row("组件", "LTGS.BKV", "8Y1 974 143 H", "1516664355 / 1", "KSK", "2026-07-28 04:00"),
        _row("组件", "MAIN BATT", "32424494", "1467123456 / 2", "KSK", "-"),
        _row("组件", "526A_MAIN BATT", " 32424494 ", "1469000001 / 1", "KSK", "-"),
        # 孤儿草稿
        _row("组件", "-", "-", "1542316298 / 0.01", "-", "-"),
        _row("组件", "坏行", "-", "不是号码", "-", "-"),  # 解析失败跳过
    ])
    r = c.post(
        "/api/machine/mds/import",
        headers={"X-API-Key": key},
        files={"file": ("查找结果_MDS (3).xlsx", data, _XLSX_MIME)},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inserted"] == 4
    assert body["skipped"] == 1                      # 「不是号码」
    assert "32424494" in body["part_dup_groups"]     # 同零件号两条 MDS → 冲突

    d = c.get("/api/machine/mds/part-duplicates", headers={"X-API-Key": key}).json()
    assert d["total"] >= 1
    mains = {x["imds_main"] for x in d["groups"]["32424494"]}
    assert mains == {"1467123456", "1469000001"}
    # 零件号清洗:去空格
    assert d["groups"]["32424494"][0]["part_no"] == "32424494"

    o = c.get("/api/machine/mds/orphans", headers={"X-API-Key": key}).json()
    assert o["total"] == 4                            # 导出里没有模块号列 → 全是孤儿
    assert any(x["imds_main"] == "1542316298" and x["imds_version"] == "0.01" for x in o["items"])


def test_reimport_is_idempotent_and_keeps_module(client, isolated_db):
    c, key = client
    h = {"X-API-Key": key}
    data = _export_file([_row("组件", "LTGS.BKV", "8Y1 974 143 H", "1516664888 / 1", "KSK", "-")])
    files = {"file": ("a.xlsx", data, _OCTET)}
    r1 = c.post("/api/machine/mds/import", headers=h, files=files)
    assert r1.json()["inserted"] == 1

    # 第二次导入同一件:不新增;即便模块号列缺失也不抹掉已有值(导出本来就没有该列)
    r2 = c.post("/api/machine/mds/import", headers=h, files=files)
    assert r2.json()["inserted"] == 0
    assert r2.json()["updated"] == 1

    # 手工登记模块号后再导入 → 不丢
    from sqlalchemy import select

    from app.models import MdsRecord

    with isolated_db.SessionLocal() as db:
        rec = db.execute(select(MdsRecord).where(MdsRecord.imds_main == "1516664888")).scalar_one()
        rec.module_no_norm = "30G971558AB"
        db.commit()
    r3 = c.post("/api/machine/mds/import", headers=h, files=files)
    assert r3.json()["updated"] == 1
    with isolated_db.SessionLocal() as db:
        rec = db.execute(select(MdsRecord).where(MdsRecord.imds_main == "1516664888")).scalar_one()
        assert rec.module_no_norm == "30G971558AB"


def test_same_main_twice_in_one_file(client, isolated_db):
    """同文件内同主号多行(草稿0.01+正式1):第二行必须走 update,不能 insert 撞唯一约束。

    注意:conftest 是 session 级共享临时库,主号不能与其他测试用例撞
    (1516664355 已被 test_import_cleaning_orphan_and_conflict 占用)。
    """
    c, key = client
    data = _export_file([
        _row("组件", "LTGS.BKV", "8Y1 974 143 H", "1516664777 / 0.01", "-", "-"),
        _row("组件", "LTGS.BKV", "8Y1 974 143 H", "1516664777 / 1", "KSK", "-"),
    ])
    r = c.post(
        "/api/machine/mds/import",
        headers={"X-API-Key": key},
        files={"file": ("dup.xlsx", data, _XLSX_MIME)},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inserted"] == 1
    assert body["updated"] == 1
    assert body["dup_in_file"] == 1
    # 后行覆盖前行:版本与供应商取正式版
    from sqlalchemy import select

    from app.models import MdsRecord

    with isolated_db.SessionLocal() as db:
        rec = db.execute(select(MdsRecord).where(MdsRecord.imds_main == "1516664777")).scalar_one()
        assert rec.imds_version == "1"
        assert rec.supplier == "KSK"


def test_mds_lookup_by_mains(client):
    """批量脚本用:主号 → 命名/零件号,给官网树行文本对账。"""
    c, key = client
    data = _export_file([
        _row("组件", "ASM TERM F MTS", "1911000", "1550000001 / 1", "KSK", "-"),
        _row("组件", "-", "-", "1550000002 / 1", "-", "-"),   # 无命名也能查到(name 空)
    ])
    r = c.post(
        "/api/machine/mds/import",
        headers={"X-API-Key": key},
        files={"file": ("lk.xlsx", data, _XLSX_MIME)},
    )
    assert r.status_code == 200, r.text

    d = c.get("/api/machine/mds/lookup",
              params={"mains": "1550000001,1550000002,9999999999"},
              headers={"X-API-Key": key}).json()
    got = {x["imds_main"]: x for x in d["items"]}
    assert got["1550000001"]["name"] == "ASM TERM F MTS"
    assert got["1550000001"]["part_no"] == "1911000"
    assert got["1550000002"]["name"] == ""          # 导出里 `-` 清洗成空
    assert "9999999999" not in got                   # 库里没有的不返回
    # 非数字主号直接忽略
    d2 = c.get("/api/machine/mds/lookup", params={"mains": "abc,"},
               headers={"X-API-Key": key}).json()
    assert d2["items"] == []


def test_import_requires_api_key_and_bad_file(client):
    c, key = client
    files = {"file": ("x.xlsx", b"xx", _OCTET)}
    r = c.post("/api/machine/mds/import", files=files)
    assert r.status_code == 401
    # 表头里没有「ID/版本」列 = 不是官网查找结果清单 → 拒收
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["类型", "命名"])
    buf = io.BytesIO()
    wb.save(buf)
    r2 = c.post("/api/machine/mds/import", headers={"X-API-Key": key},
                files={"file": ("bad.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r2.status_code == 400
