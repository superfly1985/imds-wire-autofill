"""项目域:对应 IMDS状态跟踪表 的各 sheet(FAW-IMDS / PPE-IMDS / VOLVO-IMDS / CAMDS)。

各 sheet 为互斥项目域,模块号重叠为 0(实测),只能按域分别管理。
"""

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 域编码,建议与源 sheet 名一致:FAW-IMDS / PPE-IMDS / VOLVO-IMDS / CAMDS
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128), default="", comment="展示名,如 一汽-大众")
    source_sheet: Mapped[str] = mapped_column(String(64), default="", comment="来源 sheet 名(导入映射用)")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="CAMDS 等遗留域标记 inactive")
    sort_no: Mapped[int] = mapped_column(Integer, default=0, comment="展示排序")
    remark: Mapped[str] = mapped_column(Text, default="")
