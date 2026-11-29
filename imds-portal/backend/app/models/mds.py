"""MDS 登记事实表:以 IMDS 主号为唯一键的「官网维度」清单。

为什么单独立这张表(2026-11-29 用户指出,官网导出实锤):
    自建平台原来以 module_no_norm 为主关联键,但官网里真正的唯一键是 **IMDS 主号**;
    模块号反而是会重复/缺失的——
      · 多人登记时同一零件号被不同命名登记成多条 MDS(实测 24 组,如
        `526A_MAIN BATT` 与 `MAIN BATT` 两套命名占用同一批电池零件号);
      · 有人编辑完 MDS 却没登记模块号(实测 1 条 `Component_1542316298/0.01` 孤儿草稿)。
    把「官网事实」(imds_main 唯一)和「项目关联」(module_no_norm,可空)拆开后,
    重复登记就不再产生两条跟踪行,而是同一事实 + 冲突标记,跟踪不会错。

数据来源:IMDS 官网「组件查找 → 全部查找」导出的清单(查找结果_MDS*.xlsx,表头在第 2 行)。
"""

from sqlalchemy import Boolean, Date, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin


class MdsRecord(TimestampMixin, Base):
    __tablename__ = "mds_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 官网唯一键:`/` 前的主号,去空格(导出实测 280 行仅 279 个主号,重复的是同件草稿+正式版)
    imds_main: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    imds_version: Mapped[str | None] = mapped_column(String(16), nullable=True, comment="清单里的当前版本;0.01=草稿")

    mds_type: Mapped[str] = mapped_column(String(32), default="", comment="类型列:组件/半成组件/材料…")
    name: Mapped[str] = mapped_column(String(255), default="", comment="命名(LTGS.BKV 等)")
    # 清洗:去空格/下划线;官网导出的零件号常带空格与 `-`
    part_no: Mapped[str] = mapped_column(String(64), default="", index=True, comment="零件/条目号(规范化)")
    part_no_raw: Mapped[str] = mapped_column(String(128), default="")
    supplier: Mapped[str] = mapped_column(String(128), default="")

    status_change_raw: Mapped[str] = mapped_column(String(64), default="", comment="最近的状态变动(原串)")
    accepted_reg: Mapped[str] = mapped_column(String(128), default="", comment="已接受的注册请求")
    first_request_date: Mapped[Date | None] = mapped_column(Date, nullable=True)
    first_request_raw: Mapped[str] = mapped_column(String(32), default="")
    last_submit_date: Mapped[Date | None] = mapped_column(Date, nullable=True)
    last_submit_raw: Mapped[str] = mapped_column(String(32), default="")

    scip_no: Mapped[str] = mapped_column(String(64), default="")
    scip_sub_no: Mapped[str] = mapped_column(String(64), default="")
    eu_produced: Mapped[str] = mapped_column(String(32), default="")
    svhc_needed: Mapped[str] = mapped_column(String(32), default="")

    # 项目关联(可空!):登记的模块号。空 = 官网有、平台还没登记模块号 → 孤儿,跟踪时要单独露出
    module_no_norm: Mapped[str] = mapped_column(String(64), default="", index=True)

    # 同一零件号对应多条 MDS(不同命名/不同人登记)——跟踪对账时要人工裁决的冲突件
    conflict_part_multi: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    source_file: Mapped[str] = mapped_column(String(255), default="", comment="来源导出文件名")
    remark: Mapped[Text] = mapped_column(Text, default="")

    __table_args__ = (
        UniqueConstraint("imds_main", name="uq_mds_main"),
    )
