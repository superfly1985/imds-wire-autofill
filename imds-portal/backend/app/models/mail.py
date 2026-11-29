"""邮件收发配置/水位/处理留账。移植自 70.Config_Search_Ref(单行表模式)。

mail_config:一个邮箱账户的收发配置;授权码 Fernet 密文,永不明文回传。
mail_state:轮询水位与运行状态;运行中标志用内存 Event 不落库。
mail_history:每个附件一条处理记录;历史查询走本表不扫备份目录。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class MailConfig(Base):
    """单行表(id=1);授权码密文存储,接口只回传 has_auth_code 布尔。"""

    __tablename__ = "mail_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    imap_host: Mapped[str] = mapped_column(String(128), default="imap.qq.com")
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    email: Mapped[str] = mapped_column(String(255), default="")
    auth_code_enc: Mapped[str] = mapped_column(Text, default="")
    smtp_host: Mapped[str] = mapped_column(String(128), default="smtp.qq.com")
    smtp_port: Mapped[int] = mapped_column(Integer, default=465)
    smtp_security: Mapped[str] = mapped_column(String(16), default="ssl")  # ssl|starttls
    imap_id_params: Mapped[str] = mapped_column(Text, default="")  # JSON,空=不发 IMAP ID
    use_idle: Mapped[bool] = mapped_column(Boolean, default=True)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, default=60)
    first_run_skip_history: Mapped[bool] = mapped_column(Boolean, default=True)
    summary_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    whitelist: Mapped[str] = mapped_column(Text, default="[]")  # JSON:域名通配符数组
    whitelist_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    blacklist: Mapped[str] = mapped_column(Text, default="[]")  # JSON:域名通配符数组
    blacklist_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    alert_recipients: Mapped[str] = mapped_column(Text, default="[]")  # JSON:邮箱数组
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MailState(Base):
    """单行表(id=1);UIDVALIDITY 变化即重置水位。"""

    __tablename__ = "mail_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    uidvalidity: Mapped[int] = mapped_column(Integer, default=0)
    last_uid: Mapped[int] = mapped_column(Integer, default=0)
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MailHistory(Base):
    """每个附件一条处理记录。result_type: import/duplicate/ignored/failed。"""

    __tablename__ = "mail_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[str] = mapped_column(String(512), default="")
    uid: Mapped[int] = mapped_column(Integer, default=0)
    subject: Mapped[str] = mapped_column(String(512), default="")
    sender: Mapped[str] = mapped_column(String(255), default="", index=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attachment_name: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    result_type: Mapped[str] = mapped_column(String(16), default="", index=True)
    rows_inserted: Mapped[int] = mapped_column(Integer, default=0)
    rows_updated: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="success")  # success|failed
    error_detail: Mapped[str] = mapped_column(Text, default="")
    backup_dir: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True
    )
