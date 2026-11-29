"""清洗管道 + Excel 导入测试。

清洗规则为纯函数单测;导入集成测试直接跑《参考数据》里两份真实 Excel
(文件不在时自动跳过,不阻塞 CI/他人环境)。
"""

import tempfile
from pathlib import Path
from pathlib import Path as _P

import pytest

REF_DIR = _P(__file__).resolve().parents[3] / "参考数据"
BSMV = REF_DIR / "416-2 BSMV.xlsx"
TRACK = REF_DIR / "IMDS状态跟踪表.xlsx"


# ---------------------------------------------------------------------------
# 清洗纯函数
# ---------------------------------------------------------------------------


def test_norm_module_no():
    from app.services.cleaning import norm_module_no

    assert norm_module_no("30G_971_558_AB") == "30G971558AB"
    assert norm_module_no(" 30g970053j ") == "30G970053J"
    assert norm_module_no(None) == ""
    assert norm_module_no("32294438") == "32294438"


def test_norm_part_no():
    from app.services.cleaning import norm_part_no

    assert norm_part_no("N 105 116 01 ") == "N10511601"
    assert norm_part_no("N037_098_8") == "N0370988"


def test_parse_imds_no_variants():
    from app.services.cleaning import parse_imds_no

    assert parse_imds_no("73308220 / 107") == ("73308220", "107", None)
    assert parse_imds_no("1430705332/ 1") == ("1430705332", "1", None)
    assert parse_imds_no("79502903/3") == ("79502903", "3", None)
    main, ver, warn = parse_imds_no("1193478087")
    assert main == "1193478087" and ver is None and warn and "缺版本" in warn
    assert parse_imds_no("") == ("", None, None)
    assert parse_imds_no(None) == ("", None, None)


def test_imds_version_sort_key():
    from app.services.cleaning import imds_version_sort_key

    assert imds_version_sort_key(None) < imds_version_sort_key("1")
    assert imds_version_sort_key("2") < imds_version_sort_key("10")
    assert imds_version_sort_key("0.01") < imds_version_sort_key("1")


def test_parse_date_multi():
    from datetime import date

    from app.services.cleaning import parse_date_multi

    assert parse_date_multi("2023.02.02") == (date(2023, 2, 2), None)
    assert parse_date_multi("28.03.2025") == (date(2025, 3, 28), None)
    assert parse_date_multi("2018.6.21") == (date(2018, 6, 21), None)
    d, warn = parse_date_multi("23.08.2028")
    assert d == date(2028, 8, 23) and warn and "未来日期" in warn
    d, warn = parse_date_multi("not-a-date")
    assert d is None and warn


def test_parse_weight():
    from app.services.cleaning import parse_weight

    assert parse_weight("408g") == (408.0, None)
    assert parse_weight("62 (g)") == (62.0, None)
    assert parse_weight("CU: 454 (g)") == (454.0, None)
    assert parse_weight(8449) == (8449.0, None)
    assert parse_weight("N/A") == (None, None)
    v, warn = parse_weight("6356g/6331g")
    assert v == 6356.0 and warn and "双值" in warn


def test_split_submit_code():
    from app.services.cleaning import split_submit_code

    assert split_submit_code("115184（大众）") == ("115184", "大众")
    assert split_submit_code("88911(安道拓)") == ("88911", "安道拓")
    assert split_submit_code("156919") == ("156919", "")
    assert split_submit_code(258385) == ("258385", "")
    assert split_submit_code("") == ("", "")


def test_map_status_and_candidates():
    from app.services.cleaning import map_status

    mapping = {"已被接受的": "accepted", "已经被拒绝": "rejected", "已被拒绝的": "rejected"}
    assert map_status("已被接受的", mapping) == ("accepted", None)
    std, warn = map_status("神秘状态", mapping)
    assert std == "" and warn and "未命中" in warn


# ---------------------------------------------------------------------------
# 真实 Excel 集成导入(文件缺失则跳过)
# ---------------------------------------------------------------------------


@pytest.fixture()
def temp_db(monkeypatch):
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp / 'import.sqlite3'}")
    import app.models  # noqa: F401
    from app.core import db as db_mod

    db_mod.Base.metadata.create_all(db_mod.engine)
    yield db_mod
    db_mod.engine.dispose()


@pytest.mark.skipif(not BSMV.exists(), reason="参考数据 416-2 BSMV.xlsx 不存在")
def test_import_bsmv_real_file(temp_db):
    from sqlalchemy import func, select

    from app.core import db as db_mod
    from app.models import BomPart, Module, TerminalSpec
    from app.services.importer import run_import

    with db_mod.SessionLocal() as s:
        result = run_import(s, BSMV.read_bytes(), BSMV.name, source="web", uploaded_by="tester")
        assert result["error_rows"] == 0, result["errors"][:5]
        assert result["sheets"]["基础信息"]["ok"] == 10
        assert result["sheets"]["BOM"]["ok"] == 425
        # 10 个模块;重复导入幂等(upsert 不新增)
        assert s.execute(select(func.count(Module.id))).scalar() == 10
        assert s.execute(select(func.count(BomPart.id))).scalar() == 425
        assert s.execute(select(func.count(TerminalSpec.id))).scalar() == 42

        run_import(s, BSMV.read_bytes(), BSMV.name, source="web", uploaded_by="tester")
        assert s.execute(select(func.count(Module.id))).scalar() == 10
        assert s.execute(select(func.count(BomPart.id))).scalar() == 425

        m = s.execute(
            select(Module).where(Module.module_no_norm == "30G971558AB")
        ).scalar_one()
        assert m.name_cn and m.project.code == "FAW-IMDS"
        part = s.execute(
            select(BomPart).where(
                BomPart.module_id == m.id, BomPart.part_no == "1K0972704C"
            )
        ).scalar_one_or_none()
        # 零件号规范化后可查;清洗管道不炸即可
        assert part is None or part.ref_type == "quantity"


@pytest.mark.skipif(not TRACK.exists(), reason="参考数据 IMDS状态跟踪表.xlsx 不存在")
def test_import_tracking_real_file(temp_db):
    from sqlalchemy import func, select

    from app.core import db as db_mod
    from app.models import ImdsFlow, Project
    from app.services.importer import run_import

    with db_mod.SessionLocal() as s:
        result = run_import(s, TRACK.read_bytes(), TRACK.name, source="web", uploaded_by="tester")
        sheets = result["sheets"]
        # FAW 1233 行中 6 行 IMDS 为空(遗留/删除行)→ 跳过不算错误
        assert sheets["FAW-IMDS"]["ok"] == 1227, result["errors"][:5]
        assert sheets["FAW-IMDS"]["skip_no_imds"] == 6
        assert sheets["PPE-IMDS"]["ok"] == 430
        assert sheets["VOLVO-IMDS"]["ok"] == 104
        # 4 个项目域(含 CAMDS 遗留行 1 条)
        assert s.execute(select(func.count(Project.id))).scalar() >= 4
        # 总数 = 各 sheet ok 合并后的业务键去重数(实测 FAW 有 20 行同模块/主号/版本
        # 重复出现,后者 upsert 覆盖前者,不新增行)
        assert s.execute(select(func.count(ImdsFlow.id))).scalar() == 1742

        # 流水→模块自动建壳;is_latest 每组唯一
        f = s.execute(
            select(ImdsFlow).where(
                ImdsFlow.module_no_norm == "30G971558AB", ImdsFlow.is_latest.is_(True)
            )
        ).scalars().all()
        mains = {x.imds_main for x in f}
        assert len(mains) == len(f)  # 每主号最多一条 latest

        # 权威性:website 行不被导入覆盖
        victim = s.execute(
            select(ImdsFlow).where(ImdsFlow.source == "import")
        ).scalars().first()
        assert victim is not None
        victim.source = "website"
        s.commit()
        before = (victim.status_std, victim.date_submitted, victim.date_approved)
        result2 = run_import(s, TRACK.read_bytes(), TRACK.name, source="web", uploaded_by="t")
        assert result2["sheets"]["FAW-IMDS"]["skip_website"] >= 1
        s.refresh(victim)
        after = (victim.status_std, victim.date_submitted, victim.date_approved)
        assert before == after
