"""BOM 零件明细:属模块,官网零件的直接数据源。

业务键=(module_no_norm, part_no, ident)。
ref_type(用户拍板 + 官网实测):胶带/导线 → weight(按长度引用:官网走"添加半成组件-引用",
线密度 kg/m × 用量(米) 计算重量;DB 值沿用 'weight' 仅作类型标记),
其余 → quantity(按数量引用,官网走"添加组件-引用")。
"""

from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.mixins import TimestampMixin

WEIGHT_PART_TYPES = {"导线", "胶带"}


def derive_ref_type(part_type: str) -> str:
    """按散件名称推导引用方式:导线/胶带→weight,其余→quantity。"""
    return "weight" if (part_type or "").strip() in WEIGHT_PART_TYPES else "quantity"


class BomPart(TimestampMixin, Base):
    __tablename__ = "bom_parts"

    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int] = mapped_column(
        ForeignKey("modules.id", ondelete="CASCADE"), index=True
    )
    # 规范化零件号(用户拍板:去空格/`_`,如 `N 105 116 01 `→`N10511601`)
    part_no: Mapped[str] = mapped_column(String(64), index=True)
    part_no_raw: Mapped[str] = mapped_column(String(128), default="", comment="原始写法")
    # 切片内部编号(零件正确性校验键;官网行上显示的是供应商注册件号,不是它)
    ident: Mapped[int] = mapped_column(index=True)

    part_type: Mapped[str] = mapped_column(String(64), default="", comment="散件名称:连接器/端子/导线/胶带/卡钉/扎带")
    ref_type: Mapped[str] = mapped_column(String(16), default="quantity", comment="引用方式 quantity|weight(由 part_type 推导)")
    qty: Mapped[float | None] = mapped_column(Float, nullable=True, comment="系统用量;weight 型(导线/胶带)单位为米")
    wire_gauge: Mapped[float | None] = mapped_column(Float, nullable=True, comment="端子线径;NULL=业务性缺失(非端子件)")

    ckd_lc: Mapped[str] = mapped_column(String(16), default="", comment="CKD / LC")
    supplier: Mapped[str] = mapped_column(String(128), default="", comment="供应商(规范化)")
    bmg: Mapped[str] = mapped_column(String(128), default="", comment="BMG,如 VW#219103")

    # 散件级 IMDS(引用时按主号搜索;实测版本会过时 /3→/7,imds_ref_ver 仅参考不参与搜索)
    imds_ref_main: Mapped[str] = mapped_column(String(64), default="", index=True, comment="散件 IMDS 主号(规范化,去空格)")
    imds_ref_ver: Mapped[str | None] = mapped_column(String(16), nullable=True, comment="BOM 记录的版本,仅参考")
    imds_ref_raw: Mapped[str] = mapped_column(String(128), default="", comment="IMDS 号原始写法")

    elv_no: Mapped[str] = mapped_column(String(128), default="", comment="FAW-VW ELV Number")
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True, comment="报告时间(解析后)")
    report_date_raw: Mapped[str] = mapped_column(String(32), default="")
    main_material: Mapped[str] = mapped_column(Text, default="", comment="主要材料(自由文本)")
    test_org: Mapped[str] = mapped_column(String(64), default="", comment="送检机构 SGS/CTI")

    # ---- 官网零件回写(自动化)----
    added_flag: Mapped[bool] = mapped_column(Boolean, default=False, comment="官网零件完成标记")
    added_version: Mapped[str | None] = mapped_column(String(16), nullable=True, comment="官网实际引用的版本,如 /7(可能≠BOM 记录)")
    added_imds_main: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="官网实际引用的主号(搜索修正后可能与 BOM 不同)")
    added_at: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="回写时间 ISO 串")

    __table_args__ = (
        UniqueConstraint("module_id", "part_no", "ident", name="uq_bom_part"),
        Index("ix_bom_parts_module_add", "module_id", "added_flag"),
    )

    module = relationship("Module", lazy="joined")
