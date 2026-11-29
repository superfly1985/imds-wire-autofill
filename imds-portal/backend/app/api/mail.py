"""邮件管理 API:配置/状态/历史/自检。移植自 70.Config_Search_Ref,权限 admin。

IMDS 版去掉 parsing-rules(特征识别改为文件名关键词 + run_import,无需规则表)。
"""

import json
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import _require_admin
from app.core.db import get_db
from app.models import MailHistory
from app.services.mail_client import ImapClient, SmtpSender
from app.services.mail_crypto import decrypt_auth_code, encrypt_auth_code
from app.services.mail_store import get_or_create_config, get_or_create_state, parse_json_list

logger = logging.getLogger("imds")

router = APIRouter(prefix="/api/mail", tags=["mail"])

VIEW = [Depends(_require_admin)]
EDIT = [Depends(_require_admin)]

TYPE_LABELS = {
    "import": "Excel 导入",
    "duplicate": "重复",
    "ignored": "忽略",
    "failed": "失败",
}


class MailConfigIn(BaseModel):
    enabled: bool = False
    imap_host: str = Field(default="imap.qq.com", max_length=128)
    imap_port: int = Field(default=993, ge=1, le=65535)
    email: str = Field(default="", max_length=255)
    auth_code: str = Field(default="", max_length=255)  # 留空=不修改
    smtp_host: str = Field(default="smtp.qq.com", max_length=128)
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_security: str = Field(default="ssl")
    imap_id_params: str = Field(default="", max_length=2000)
    use_idle: bool = True
    poll_interval_seconds: int = Field(default=60, ge=15, le=86400)
    first_run_skip_history: bool = True
    summary_enabled: bool = True
    whitelist: list[str] = Field(default_factory=list, max_length=64)
    whitelist_enabled: bool = True
    blacklist: list[str] = Field(default_factory=list, max_length=64)
    blacklist_enabled: bool = False
    alert_recipients: list[str] = Field(default_factory=list, max_length=64)

    @field_validator("smtp_security")
    @classmethod
    def _security(cls, v: str) -> str:
        if v not in ("ssl", "starttls"):
            raise ValueError("smtp_security 仅支持 ssl/starttls")
        return v


def _config_out(cfg) -> dict:
    return {
        "enabled": cfg.enabled,
        "imap_host": cfg.imap_host,
        "imap_port": cfg.imap_port,
        "email": cfg.email,
        "smtp_host": cfg.smtp_host,
        "smtp_port": cfg.smtp_port,
        "smtp_security": cfg.smtp_security,
        "imap_id_params": cfg.imap_id_params,
        "use_idle": cfg.use_idle,
        "poll_interval_seconds": cfg.poll_interval_seconds,
        "first_run_skip_history": cfg.first_run_skip_history,
        "summary_enabled": cfg.summary_enabled,
        "whitelist": parse_json_list(cfg.whitelist),
        "whitelist_enabled": getattr(cfg, "whitelist_enabled", True),
        "blacklist": parse_json_list(getattr(cfg, "blacklist", "[]")),
        "blacklist_enabled": getattr(cfg, "blacklist_enabled", False),
        "alert_recipients": parse_json_list(cfg.alert_recipients),
        "has_auth_code": bool(cfg.auth_code_enc),
        "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else "",
    }


@router.get("/config", dependencies=VIEW)
def get_config(db: Session = Depends(get_db)):
    return _config_out(get_or_create_config(db))


@router.put("/config", dependencies=EDIT)
def put_config(payload: MailConfigIn, db: Session = Depends(get_db)):
    cfg = get_or_create_config(db)
    for k, v in payload.model_dump().items():
        if k == "auth_code":
            continue
        if k in ("whitelist", "blacklist", "alert_recipients"):
            setattr(cfg, k, json.dumps(v, ensure_ascii=False))
        else:
            setattr(cfg, k, v)
    if payload.auth_code:
        try:
            cfg.auth_code_enc = encrypt_auth_code(payload.auth_code)
        except RuntimeError as exc:  # MAIL_SECRET 缺失/非法等,给明确提示而非 500
            raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _config_out(cfg)


@router.get("/state", dependencies=VIEW)
def get_state(request: Request, db: Session = Depends(get_db)):
    cfg = get_or_create_config(db)
    st = get_or_create_state(db)
    worker = getattr(request.app.state, "mail_worker", None)
    return {
        "enabled": cfg.enabled,
        "running": bool(worker and worker.running),
        "idle": bool(worker and worker.idle_mode),
        "uidvalidity": st.uidvalidity,
        "last_uid": st.last_uid,
        "last_poll_at": st.last_poll_at.isoformat() if st.last_poll_at else "",
        "last_success_at": st.last_success_at.isoformat() if st.last_success_at else "",
        "last_error": st.last_error,
        "consecutive_failures": st.consecutive_failures,
    }


@router.post("/poll-now", dependencies=EDIT)
def poll_now(request: Request):
    worker = getattr(request.app.state, "mail_worker", None)
    if worker is None or not worker.poll_now():
        raise HTTPException(409, "worker 未运行(可能邮件功能未启用或刚重启)")
    return {"triggered": True}


@router.get("/history", dependencies=VIEW)
def history(
    db: Session = Depends(get_db),
    days: int = 30,
    result_type: str = "",
    sender: str = "",
    status: str = "",
    page: int = 1,
    page_size: int = 50,
):
    page, page_size = max(1, page), min(200, max(1, page_size))
    q = select(MailHistory)
    if days > 0:
        q = q.where(MailHistory.created_at >= datetime.now(UTC) - timedelta(days=days))
    if result_type:
        q = q.where(MailHistory.result_type == result_type)
    if sender:
        q = q.where(MailHistory.sender.contains(sender))
    if status in ("success", "failed"):
        q = q.where(MailHistory.status == status)
    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = (
        db.execute(
            q.order_by(MailHistory.id.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat(),
                "subject": r.subject,
                "sender": r.sender,
                "attachment_name": r.attachment_name,
                "result_type": r.result_type,
                "result_label": TYPE_LABELS.get(r.result_type, r.result_type),
                "rows_inserted": r.rows_inserted,
                "rows_updated": r.rows_updated,
                "status": r.status,
                "error_detail": r.error_detail,
                "backup_dir": r.backup_dir,
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/history/stats", dependencies=VIEW)
def history_stats(db: Session = Depends(get_db), days: int = 7):
    since = datetime.now(UTC) - timedelta(days=max(1, days))
    rows = db.execute(
        select(
            MailHistory.result_type,
            func.count(MailHistory.id),
            func.sum(MailHistory.rows_inserted),
        )
        .where(MailHistory.created_at >= since)
        .group_by(MailHistory.result_type)
    ).all()
    return [
        {
            "result_type": t,
            "result_label": TYPE_LABELS.get(t, t),
            "count": c,
            "rows_inserted": int(s or 0),
        }
        for t, c, s in rows
    ]


def _live_config(db: Session):
    """取出已配好凭据的配置;未配置或解密失败都给明确的 400。"""
    cfg = get_or_create_config(db)
    if not (cfg.email and cfg.auth_code_enc):
        raise HTTPException(400, "请先配置邮箱与授权码")
    try:
        decrypt_auth_code(cfg.auth_code_enc)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return cfg


def _decrypt_of(cfg) -> str:
    try:
        return decrypt_auth_code(cfg.auth_code_enc)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/imap-check", dependencies=EDIT)
def imap_check(db: Session = Depends(get_db)):
    cfg = _live_config(db)
    client = ImapClient(
        cfg.imap_host, cfg.imap_port, cfg.email, _decrypt_of(cfg), cfg.imap_id_params
    )
    try:
        client.connect()
        return {
            "ok": True,
            "unread": client.unread_count(),
            "idle": "IDLE" in client.capabilities(),
        }
    except Exception as exc:
        raise HTTPException(502, f"IMAP 连接失败:{exc}") from exc
    finally:
        client.close()


class SmtpTestIn(BaseModel):
    to: str = Field(min_length=3, max_length=255)

    @field_validator("to")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v:
            raise ValueError("收件地址必须含 @")
        return v


@router.post("/smtp-test", dependencies=EDIT)
def smtp_test(payload: SmtpTestIn, db: Session = Depends(get_db)):
    cfg = _live_config(db)
    sender = SmtpSender(
        cfg.smtp_host, cfg.smtp_port, cfg.smtp_security, cfg.email, _decrypt_of(cfg)
    )
    html = (
        '<p style="font-size:15px">这是一封 <b>IMDS Portal</b> 测试邮件,'
        "收到即 SMTP 配置成功。</p>"
    )
    try:
        sender.send(payload.to, "[IMDS Portal] SMTP 测试", html, "测试邮件,收到即配置成功。")
    except Exception as exc:
        raise HTTPException(502, f"SMTP 发送失败:{exc}") from exc
    return {"ok": True}
