"""端子线径表(416-2 BSMV.xlsx 端子线径 sheet):端子零件的线径与 IR/AUT 送检排序。

实测:Ident 52606 有 2 行不同线径(设计变更留痕),业务键=(ident, wire_gauge, ckd_lc)。
"""

from sqlalchemy import Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin


class TerminalSpec(TimestampMixin, Base):
    __tablename__ = "terminal_specs"

    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int | None] = mapped_column(
        ForeignKey("modules.id", ondelete="SET NULL"), nullable=True, index=True,
        comment="归属模块(源表无模块列,按零件号反查 BOM 回填)"
    )
    ident: Mapped[int] = mapped_column(index=True)
    part_no: Mapped[str] = mapped_column(String(64), default="", comment="规范化零件号")
    wire_gauge: Mapped[float | None] = mapped_column(Float, nullable=True, comment="端子线径 mm²")
    ckd_lc: Mapped[str] = mapped_column(String(16), default="")
    supplier: Mapped[str] = mapped_column(String(128), default="")
    ir_sort: Mapped[int | None] = mapped_column(index=True, comment="IR 送检排序(NULL=不属 IR)")
    aut_sort: Mapped[int | None] = mapped_column(index=True, comment="AUT 送检排序(NULL=不属 AUT)")

    __table_args__ = (
        UniqueConstraint("ident", "wire_gauge", "ckd_lc", name="uq_terminal_spec"),
    )
