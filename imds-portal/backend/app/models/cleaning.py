"""清洗规则配置(表驱动,不硬编码)+ 导入批次留痕。"""

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import TimestampMixin


class CleaningRule(TimestampMixin, Base):
    __tablename__ = "cleaning_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_key: Mapped[str] = mapped_column(String(64), unique=True, comment="规则标识:module_no_norm/imds_no/parse_date/status_map/weight_num/part_no_norm/ref_type/submit_code_split")
    name: Mapped[str] = mapped_column(String(128), comment="展示名")
    order_no: Mapped[int] = mapped_column(Integer, default=0, comment="执行顺序")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # 规则参数 JSON(如日期格式列表、重量型散件名单),改行为不改代码
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    remark: Mapped[str] = mapped_column(Text, default="")


class ImportBatch(TimestampMixin, Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), comment="上传文件名")
    sheet_name: Mapped[str] = mapped_column(String(64), default="", comment="目标 sheet")
    project_code: Mapped[str] = mapped_column(String(64), default="", comment="目标项目域编码")
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="pending(预览中)/confirmed(已入库)/failed")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    ok_rows: Mapped[int] = mapped_column(Integer, default=0)
    warn_rows: Mapped[int] = mapped_column(Integer, default=0, comment="警告行(未来日期/状态未命中/纯数字IMDS缺版本)")
    error_rows: Mapped[int] = mapped_column(Integer, default=0, comment="拒收行(模块号/IMDS 主号为空)")
    # 清洗报告:每条规则命中统计 + 警告/错误明细,JSON
    report_json: Mapped[str] = mapped_column(Text, default="{}")
    confirmed_at: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="确认入库时间 ISO 串")
