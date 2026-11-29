"""模块主表(核心):主关联键 = 规范化大众模块号 module_no_norm。

规范化规则(用户拍板):去 `_`/空格、大写,如 `30G_971_558_AB` → `30G971558AB`。
实测:规范化后与跟踪表 FAW-IMDS 10/10 全匹配,是跨文件唯一可靠关联键。
VOLVO 域的 8 位 Volvo 模块号同样存此键(字符串规范化)。
"""

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.mixins import TimestampMixin


class Module(TimestampMixin, Base):
    __tablename__ = "modules"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 规范化模块号(去`_`/空格、大写)——全系统主关联键
    module_no_norm: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # 首次见到的原始写法(如 30G_971_558_AB),原始值不丢
    module_no_raw: Mapped[str] = mapped_column(String(64), default="")
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # BOM 端子切片的模块 ident(混合:6000IO / 699614)
    module_ident: Mapped[str] = mapped_column(String(64), default="")

    # 基础信息 sheet 主数据
    name_de: Mapped[str] = mapped_column(String(255), default="", comment="德文名,如 LTGS.TUERSTEUERGER")
    name_cn: Mapped[str] = mapped_column(String(255), default="", comment="中文名,如 线束-门护板")
    drawing_no: Mapped[str] = mapped_column(String(64), default="", comment="图纸号 TAB016427FK")
    drawing_date: Mapped[date | None] = mapped_column(Date, nullable=True, comment="图纸日期(解析后)")
    drawing_date_raw: Mapped[str] = mapped_column(String(32), default="", comment="图纸日期原始值")
    weight_g: Mapped[float | None] = mapped_column(Float, nullable=True, comment="认可重量(数值化,克)")
    weight_raw: Mapped[str] = mapped_column(String(64), default="", comment="重量原始值,如 CU: 454 (g)")
    vehicle_type: Mapped[str] = mapped_column(String(64), default="", comment="车型 IR/AUT/E6L-AUT(大小写规范化)")
    slice_vehicle_code: Mapped[str] = mapped_column(String(64), default="", comment="端子切片车型项目代码 VW416/2CN_K1")
    tooling_report_no: Mapped[str] = mapped_column(String(128), default="", comment="工装检验报告编号 KSD-416/2-IR-PA")
    aem_frozen: Mapped[str] = mapped_column(String(128), default="", comment="冻结AEM KW_016_575_DB_1048")
    remark: Mapped[str] = mapped_column(Text, default="")

    project = relationship("Project", lazy="joined")

    __table_args__ = (
        Index("ix_modules_project", "project_id"),
    )
