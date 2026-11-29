"""零件进度跟踪:自动化回写,模块级状态机。

状态机(设计待拍板 #3):未开始 → 进行中 → 待检查 → 已提交 → 已接受 / 被拒。
"""

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin

PROGRESS_STATES = ("未开始", "进行中", "待检查", "已提交", "已接受", "被拒")


class ModuleProgress(TimestampMixin, Base):
    __tablename__ = "module_progress"

    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int] = mapped_column(
        ForeignKey("modules.id", ondelete="CASCADE"), unique=True, index=True
    )
    state: Mapped[str] = mapped_column(String(16), default="未开始", index=True)
    parts_total: Mapped[int] = mapped_column(Integer, default=0, comment="BOM 零件总数")
    parts_done: Mapped[int] = mapped_column(Integer, default=0, comment="已添加零件数(added_flag 汇总)")
    progress_pct: Mapped[float | None] = mapped_column(Float, nullable=True, comment="完成百分比")
    last_action: Mapped[str] = mapped_column(String(255), default="", comment="最近操作,如 added part ident=24346")
    last_action_at: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="最近操作时间 ISO 串")
    remark: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (
        UniqueConstraint("module_id", name="uq_module_progress"),
    )
