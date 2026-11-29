"""IMDS 提交/审批流水:对应 IMDS状态跟踪表 各 sheet 的行。

业务键=(module_no_norm, imds_main, imds_version)。同一模块多行 = 多版本提交历史。

数据权威性(用户拍板):**官网获取的数据永远比导入的数据权威**。
提交日期/审批日期/状态是后续「查询回填」功能的输入——自动化从官网读到的值
回写后标记 source=website,后续 Excel 导入不得覆盖(source=import)。
版本 0.01 = 编辑中未提交状态(workcopy)。
"""

from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin

# 状态标准值(经 status_dict 映射)
STATUS_PROCESSING = "processing"      # 正在被处理
STATUS_UNBROWSED = "unbrowsed"        # 还未被浏览
STATUS_BROWSED = "browsed"            # 已被浏览的
STATUS_ACCEPTED = "accepted"          # 已被接受的
STATUS_REJECTED = "rejected"          # 已被拒绝的/已经被拒绝
STATUS_CANCELLED = "cancelled"        # 取消…/cancelled by sender
STATUS_DRAFT = "draft"                # 0.01 编辑中未提交(官网 workcopy)

SOURCE_IMPORT = "import"    # Excel 导入
SOURCE_WEBSITE = "website"  # 官网回填(权威)


class ImdsFlow(TimestampMixin, Base):
    __tablename__ = "imds_flows"

    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int | None] = mapped_column(
        ForeignKey("modules.id", ondelete="SET NULL"), nullable=True, index=True,
        comment="关联模块;导入时按 module_no_norm 匹配回填"
    )
    module_no_norm: Mapped[str] = mapped_column(String(64), index=True, comment="规范化模块号(VW 或 Volvo)")
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )

    imds_main: Mapped[str] = mapped_column(String(64), index=True, comment="IMDS 主号(规范化,去空格,`/`前段)")
    imds_version: Mapped[str | None] = mapped_column(String(16), nullable=True, comment="版本(`/`后段);纯数字原值→NULL;0.01=编辑中未提交")
    imds_raw: Mapped[str] = mapped_column(String(128), default="", comment="IMDS 号原始写法")

    project_phase: Mapped[str] = mapped_column(String(64), default="", comment="项目/阶段编码,如 BSUV PA IR / 623B TT")
    name_de: Mapped[str] = mapped_column(String(255), default="", comment="德文描述(流水行自带)")
    drawing_no: Mapped[str] = mapped_column(String(64), default="", comment="图纸号(流水行自带)")

    weight_submitted_g: Mapped[float | None] = mapped_column(Float, nullable=True, comment="提交重量(数值化,克)")
    weight_submitted_raw: Mapped[str] = mapped_column(String(64), default="")
    weight_approved_g: Mapped[float | None] = mapped_column(Float, nullable=True, comment="认可重量(数值化,克)")
    weight_approved_raw: Mapped[str] = mapped_column(String(64), default="", comment="认可重量原始值,含 VOLVO 双值 6356g/6331g")
    weight_calculated_g: Mapped[float | None] = mapped_column(Float, nullable=True, comment="计算重量(VOLVO 域)")
    weight_calculated_raw: Mapped[str] = mapped_column(String(64), default="")

    date_submitted: Mapped[date | None] = mapped_column(Date, nullable=True, comment="提交日期(查询回填核心字段)")
    date_submitted_raw: Mapped[str] = mapped_column(String(32), default="")
    date_approved: Mapped[date | None] = mapped_column(Date, nullable=True, comment="审批日期(查询回填核心字段)")
    date_approved_raw: Mapped[str] = mapped_column(String(32), default="")

    status_std: Mapped[str] = mapped_column(String(32), default="", index=True, comment="标准状态(经 status_dict 映射;查询回填核心字段)")
    status_raw: Mapped[str] = mapped_column(String(64), default="", comment="原始状态串,如 已被拒绝的/已经被拒绝")

    submit_code: Mapped[str] = mapped_column(String(64), default="", comment="提交code 数字编码(拆分后)")
    submit_org_name: Mapped[str] = mapped_column(String(128), default="", comment="提交code 中文名称(拆分后,如 大众/Volvo)")
    submit_code_raw: Mapped[str] = mapped_column(String(128), default="", comment="原始写法 115184（大众）")
    duns: Mapped[str] = mapped_column(String(32), default="", comment="邓白氏码")

    aptiv_no: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="安波福号(仅 9 行有值,代提交场景)")
    aptiv_pn: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="Aptiv PN(仅 PPE 域,PE######)")
    red_grammer_imds: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="PPE 提交红格拉默(仅 1 行有值,保留原串)")

    remark: Mapped[str] = mapped_column(Text, default="", comment="备注(含业务标签:新项目/删除/提交PPE)")

    is_latest: Mapped[bool] = mapped_column(Boolean, default=False, index=True, comment="同主号最新版本标记")
    source: Mapped[str] = mapped_column(
        String(16), default=SOURCE_IMPORT, comment="数据来源 import|website;website 权威,导入不得覆盖"
    )

    __table_args__ = (
        Index("ix_flows_module", "module_no_norm", "imds_main", "imds_version"),
        Index("ix_flows_status", "status_std", "project_id"),
    )
