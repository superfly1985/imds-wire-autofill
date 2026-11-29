"""字典表:状态枚举映射 + 组织编码字典。

status_dict:清洗与展示共用。原始写法不一致的(已被拒绝的/已经被拒绝)都映射到
同一标准值;未命中映射的新写法作为待确认候选入库(设计 4.2 规则 #4)。
"""

from sqlalchemy import Boolean, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin


class StatusDict(TimestampMixin, Base):
    __tablename__ = "status_dict"

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_value: Mapped[str] = mapped_column(String(64), comment="原始写法,如 已被拒绝的")
    std_value: Mapped[str] = mapped_column(String(32), comment="标准值:processing/unbrowsed/browsed/accepted/rejected/cancelled/draft")
    # 留空 = 全域通用;填写则仅该域生效
    project_code: Mapped[str] = mapped_column(String(64), default="", comment="限定项目域(空=通用)")
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, comment="False=导入时自动新增的待确认候选")
    remark: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (
        UniqueConstraint("raw_value", "project_code", name="uq_status_raw"),
    )


class OrgCode(TimestampMixin, Base):
    __tablename__ = "org_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # code 类型:submit_code(提交code 数字) / duns(邓白氏码) / supplier_no(供应商编号, VOLVO)
    code_type: Mapped[str] = mapped_column(String(32), index=True)
    code: Mapped[str] = mapped_column(String(64), index=True, comment="编码,如 115184 / 554526338 / AEWC5")
    org_name: Mapped[str] = mapped_column(String(128), default="", comment="名称:大众/Volvo/安道拓…(提交code 中文拆分结果)")
    project_code: Mapped[str] = mapped_column(String(64), default="", comment="限定项目域(空=通用)")
    remark: Mapped[str] = mapped_column(Text, default="")
