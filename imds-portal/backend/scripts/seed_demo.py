"""开发环境演示数据:仅用于本地开发查看页面,生产部署前清库重导。

运行:uv run python scripts/seed_demo.py
"""

import sys
from datetime import date
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: F402, E402
from app.models import BomPart, ImdsFlow, Module, ModuleProgress, Project  # noqa: E402
from app.services.passwords import hash_password  # noqa: E402
from app.models import User  # noqa: E402


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        if s.query(Project).count() > 0:
            print("已有数据,跳过灌入(避免重复)")
            return

        faw = Project(code="FAW-IMDS", name="一汽-大众", source_sheet="FAW-IMDS", sort_no=1)
        ppe = Project(code="PPE-IMDS", name="PPE(奥迪/保时捷)", source_sheet="PPE-IMDS", sort_no=2)
        s.add_all([faw, ppe])
        s.flush()

        # 模块1:30G971558AB(官网实测过的模块)
        m1 = Module(
            module_no_norm="30G971558AB", module_no_raw="30G_971_558_AB", project_id=faw.id,
            name_de="LTGS.TUERSTEUERGER", name_cn="线束-门控单元", drawing_no="TAB016427FK",
            weight_g=36.0, weight_raw="36 (g)", vehicle_type="IR", aem_frozen="KW_016_427_FK_1048",
        )
        s.add(m1)
        s.flush()
        s.add_all([
            BomPart(module_id=m1.id, part_no="LTGS.TUERSTEUERGER", part_no_raw="LTGS.TUERSTEUERGER",
                    ident=10508, part_type="线束模块", ref_type="quantity", qty=1,
                    supplier="LEAR", imds_ref_main="155491000", added_flag=True, added_version="/1"),
            BomPart(module_id=m1.id, part_no="1K0972704C", part_no_raw="1K0972704C",
                    ident=107, part_type="连接器", ref_type="quantity", qty=13,
                    ckd_lc="CKD", supplier="TE", imds_ref_main="73308220", imds_ref_ver="107",
                    added_flag=True, added_version="/107"),
            BomPart(module_id=m1.id, part_no="554060288", part_no_raw="554060288",
                    ident=11002, part_type="连接器", ref_type="quantity", qty=3,
                    ckd_lc="LC", supplier="YAZAKI", imds_ref_main="554060288", imds_ref_ver="4",
                    added_flag=True, added_version="/4"),
            BomPart(module_id=m1.id, part_no="N10385003", part_no_raw="N 103 850 03",
                    ident=24346, part_type="导线", ref_type="weight", qty=2.8,
                    ckd_lc="CKD", supplier="LEONI"),
            BomPart(module_id=m1.id, part_no="1430705332", part_no_raw="1430705332",
                    ident=90001, part_type="胶带", ref_type="weight", qty=0.024, supplier="TESA"),
            BomPart(module_id=m1.id, part_no="N10511601", part_no_raw="N 105 116 01 ",
                    ident=24001, part_type="端子", ref_type="quantity", qty=26, wire_gauge=0.35,
                    ckd_lc="CKD", supplier="TE", imds_ref_main="79502903", imds_ref_ver="3"),
        ])
        s.add_all([
            ImdsFlow(module_id=m1.id, module_no_norm="30G971558AB", project_id=faw.id,
                     imds_main="1542074870", imds_version="0.01", imds_raw="1542074870/0.01",
                     status_std="draft", source="website", is_latest=False),
            ImdsFlow(module_id=m1.id, module_no_norm="30G971558AB", project_id=faw.id,
                     imds_main="1542074870", imds_version="1", imds_raw="1542074870/1",
                     project_phase="BSUV PA IR", weight_submitted_g=36.0, weight_approved_g=36.0,
                     date_submitted=date(2026, 11, 30), status_std="processing", status_raw="正在被处理",
                     submit_code="115184", submit_org_name="大众", duns="554526338",
                     source="import", is_latest=True),
        ])
        s.add(ModuleProgress(module_id=m1.id, state="进行中", parts_total=20, parts_done=6, progress_pct=30.0))

        # 模块2/3:简单样例
        m2 = Module(
            module_no_norm="30G970053J", module_no_raw="30G970053J", project_id=faw.id,
            name_de="LTGS.HECKKL.ENTRGL", name_cn="线束-后备箱盖开启", drawing_no="TAB016575DB",
            weight_g=454.0, weight_raw="CU: 454 (g)", vehicle_type="AUT",
        )
        s.add(m2)
        s.flush()
        s.add_all([
            BomPart(module_id=m2.id, part_no="N90467202", part_no_raw="N 904 672 02",
                    ident=6001, part_type="卡钉", ref_type="quantity", qty=8, supplier="AUDI"),
            BomPart(module_id=m2.id, part_no="N10511601", part_no_raw="N 105 116 01 ",
                    ident=6002, part_type="端子", ref_type="quantity", qty=40, wire_gauge=0.5,
                    supplier="TE", imds_ref_main="79502903", imds_ref_ver="3"),
        ])
        s.add(ImdsFlow(module_id=m2.id, module_no_norm="30G970053J", project_id=faw.id,
                       imds_main="1193478087", imds_version="2", is_latest=True,
                       project_phase="BSUV PA AUT", weight_submitted_g=408.0, weight_approved_g=195.0,
                       date_submitted=date(2023, 2, 2), date_approved=date(2023, 2, 7),
                       status_std="accepted", status_raw="已被接受的",
                       submit_code="115184", submit_org_name="大众", duns="554526338", source="import"))
        s.add(ModuleProgress(module_id=m2.id, state="已接受", parts_total=12, parts_done=12, progress_pct=100.0))

        m3 = Module(
            module_no_norm="85D971365", module_no_raw="85D971365", project_id=ppe.id,
            name_de="LTGS.SITZ", name_cn="线束-座椅", drawing_no="TAB027145QG",
            vehicle_type="E6L-AUT", weight_g=62.0, weight_raw="62 (g)",
        )
        s.add(m3)
        s.flush()
        s.add(BomPart(module_id=m3.id, part_no="PE576248", part_no_raw="PE576248",
                      ident=30001, part_type="连接器", ref_type="quantity", qty=2,
                      supplier="APTIV", imds_ref_main="1250484898", imds_ref_ver="1"))
        s.add(ImdsFlow(module_id=m3.id, module_no_norm="85D971365", project_id=ppe.id,
                       imds_main="1250484898", imds_version="1", is_latest=True,
                       project_phase="E6L", weight_submitted_g=62.0,
                       date_submitted=date(2024, 6, 28), status_std="unbrowsed", status_raw="还未被浏览",
                       submit_code="258385", duns="554526338", source="import"))
        s.add(ModuleProgress(module_id=m3.id, state="未开始", parts_total=5, parts_done=0))

        # 演示管理员(生产部署前务必删掉本用户或改密)
        if s.query(User).count() == 0:
            s.add(User(employee_number="DEMO", username="admin", display_name="演示管理员",
                       password_hash=hash_password("admin123"), is_admin=True))

        s.commit()
        print("演示数据灌入完成:项目域2 模块3 零件9 流水3")


if __name__ == "__main__":
    main()
