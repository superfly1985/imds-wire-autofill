"""IMAP 收信 worker:常驻线程,IDLE 优先,轮询兜底。移植自 70.Config_Search_Ref。

与 CS 的差异(核心改造):附件解析从 htm 订单/配置改为 **Excel 特征识别 +
run_import(source="email")**,即邮件通道与网页上传按钮共用同一套导入管道:
- .xlsx/.xlsm 附件 → 文件名特征识别(含 imds/bsmv/跟踪表/camds)→ run_import;
- .zip → 解出 Excel 逐个走上述流程(zip 炸弹防护保留);
- 其他附件 → ignored 跳过(邮件常带 pdf/图片等无关附件)。

全部状态在库(mail_state);配置每轮从库重读(改完即生效);异常必落日志与
mail_history,无静默分支。
"""

from __future__ import annotations

import fnmatch
import hashlib
import logging
import re
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models import MailHistory
from app.services.importer import run_import
from app.services.mail_client import ImapClient, MailAttachment, MailMessage, SmtpSender
from app.services.mail_crypto import decrypt_auth_code
from app.services.mail_render import RenderRow, render_alert, render_summary
from app.services.mail_store import (
    get_or_create_config,
    get_or_create_state,
    parse_json_list,
)

logger = logging.getLogger("imds")

IDLE_WINDOW_SECONDS = 15
FETCH_BATCH = 50
RETRY_TIMES = 3
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 100
BACKUP_RETENTION_DAYS = 30
CLEANUP_INTERVAL_SECONDS = 3600
# 同地址回执聚合防抖:首封回执起等待 N 秒,期间新回执聚合进来并刷新等待,静默满 N 秒合并发一封。
# 副作用是天然限流:同地址发信间隔 >= N 秒(6 封/分钟),远低于 QQ 经验风控线(约 30 封/分钟)。
# IDLE 15s/轮询兜底唤醒 flush,实际发送延迟最多 N 秒 + 一个轮次。
SUMMARY_DEBOUNCE_SECONDS = 10

# 特征识别:文件名含这些关键词(不分大小写)才走导入;否则视为无关附件忽略
IMDS_NAME_KEYWORDS = ("imds", "bsmv", "跟踪表", "camds")

EXCEL_EXTS = (".xlsx", ".xlsm")


@dataclass
class Outcome:
    attachment: str
    sha256: str = ""
    result_type: str = ""  # import/duplicate/ignored/failed
    ok: bool = True
    ignored: bool = False
    inserted: int = 0
    updated: int = 0
    error: str = ""


def _safe_name(name: str) -> str:
    return Path(name.replace("\\", "/")).name or "unnamed"


def _match_patterns(domain: str, patterns: list[str]) -> bool:
    """域名通配符匹配:`*.x.com` 匹配 x.com 本域及全部子域,其余模式走 fnmatch(忽略大小写)。"""
    for p in patterns:
        p = p.strip().lower()
        if not p:
            continue
        if p.startswith("*."):
            suffix = p[1:]  # ".x.com"
            if domain == suffix[1:] or domain.endswith(suffix):
                return True
        elif fnmatch.fnmatch(domain, p):
            return True
    return False


def _sender_allowed(domain: str, cfg) -> tuple[bool, str]:
    """发件人域名判定,返回 (是否放行, 拒收原因)。

    - 白名单开:仅放行命中白名单的域名(启用且列表为空 = 拒收一切);
      白名单关:不按白名单过滤。
    - 黑名单兜底:黑名单开启且命中即拒收,优先级高于白名单放行
      (双开时,命中黑名单的域名即使也在白名单里也被禁用)。
    """
    if getattr(cfg, "blacklist_enabled", False) and _match_patterns(
        domain, parse_json_list(getattr(cfg, "blacklist", "[]"))
    ):
        return False, "blacklist"
    if getattr(cfg, "whitelist_enabled", True) and not _match_patterns(
        domain, parse_json_list(cfg.whitelist)
    ):
        return False, "whitelist"
    return True, ""


def _is_imds_excel(name: str) -> bool:
    """特征识别:Excel 且文件名命中 IMDS 相关关键词。"""
    lower = name.lower()
    return lower.endswith(EXCEL_EXTS) and any(k in lower for k in IMDS_NAME_KEYWORDS)


def _iter_excel_files(name: str, content: bytes) -> list[tuple[str, bytes]]:
    """从附件提取 Excel 文件列表:xlsx/xlsm 直接用;zip 解出全部 Excel。"""
    lower = name.lower()
    if lower.endswith(EXCEL_EXTS):
        return [(name, content)]
    if lower.endswith(".zip"):
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError("zip 条目数超上限")
            if sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
                raise ValueError("zip 解压总大小超上限")
            return [
                (Path(i.filename).name, zf.read(i))
                for i in infos
                if i.filename.lower().endswith(EXCEL_EXTS)
            ]
    return []


class MailWorker:
    """单实例常驻线程;配置/水位全在库,进程重启自动接续。"""

    def __init__(
        self,
        client_factory=None,
        sender_factory=None,
        backup_root: Path | None = None,
        retry_sleep=lambda s: time.sleep(s),
    ):
        self._client_factory = client_factory or self._default_client
        self._sender_factory = sender_factory or self._default_sender
        self._backup_root = backup_root
        self._retry_sleep = retry_sleep
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._client = None
        self._idle_ok = False
        self._last_cleanup = 0.0
        self._pending_summaries: dict[str, list[RenderRow]] = {}
        self._pending_last: dict[str, float] = {}  # 地址 → 最近一次累积时间(防抖刷新点)

    # ---- 工厂(生产用;测试注入 fake) ----
    def _default_client(self, cfg):
        return ImapClient(
            cfg.imap_host,
            cfg.imap_port,
            cfg.email,
            decrypt_auth_code(cfg.auth_code_enc),
            cfg.imap_id_params,
        )

    def _default_sender(self, cfg):
        return SmtpSender(
            cfg.smtp_host,
            cfg.smtp_port,
            cfg.smtp_security,
            cfg.email,
            decrypt_auth_code(cfg.auth_code_enc),
        )

    @property
    def backup_root(self) -> Path:
        if self._backup_root is not None:
            return self._backup_root
        from app.core.config import get_settings

        return get_settings().data_dir / "mail_backup"

    # ---- 生命周期 ----
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mail-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def poll_now(self) -> bool:
        """手动触发下一轮;线程已停返回 False。"""
        if not (self._thread and self._thread.is_alive()):
            return False
        self._wake.set()
        return True

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def idle_mode(self) -> bool:
        return self._idle_ok

    def _run(self) -> None:
        backoff = 30.0
        while not self._stop.is_set():
            try:
                if self.run_cycle():
                    backoff = 30.0
            except Exception as exc:  # 连接/轮询异常:退避后重试
                logger.exception("mail worker cycle failed: %s", exc)
                self._record_error(str(exc))
                self._disconnect()
                if self._stop.wait(min(backoff, 600.0)):
                    break
                backoff *= 2
                continue
            self._wake.clear()
            if self._stop.is_set():  # stop 的唤醒可能刚被 clear,须补查
                break
            if self._client is not None and self._idle_ok:
                try:
                    self._client.idle_wait(IDLE_WINDOW_SECONDS)
                except Exception:
                    logger.exception("idle_wait failed, reconnect next cycle")
                    self._disconnect()
            elif self._wait_interval():
                break

    def _wait_interval(self) -> bool:
        with SessionLocal() as db:
            cfg = get_or_create_config(db)
            interval = max(15, cfg.poll_interval_seconds)
        return self._wake.wait(timeout=interval) and self._stop.is_set()

    def _disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
        self._client = None
        self._idle_ok = False

    def _record_error(self, message: str) -> None:
        with SessionLocal() as db:
            st = get_or_create_state(db)
            st.last_error = message[:2000]
            st.consecutive_failures += 1
            db.commit()

    # ---- 单轮:连接 → 收信 → 汇总(公开给测试直接调) ----
    def run_cycle(self) -> bool:
        started = time.monotonic()
        with SessionLocal() as db:
            cfg = get_or_create_config(db)
            if not cfg.enabled:
                return False
            state = get_or_create_state(db)
            state.last_poll_at = datetime.now(UTC)
            db.commit()
        if self._client is None:
            self._client = self._client_factory(cfg)
            self._client.connect()
            self._init_watermark(cfg)
        self._idle_ok = "IDLE" in self._client.capabilities()
        batch: dict[str, list[Outcome]] = {}
        with SessionLocal() as db:
            state = get_or_create_state(db)
            while True:
                msgs = self._client.fetch_since(state.last_uid, FETCH_BATCH)
                if not msgs:
                    break
                for msg in msgs:
                    batch.setdefault(msg.sender_addr, []).extend(
                        self._process_message(msg, cfg)
                    )
                    state.last_uid = msg.uid
                    state.last_success_at = datetime.now(UTC)
                    state.consecutive_failures = 0
                    state.last_error = ""
                    db.commit()
        self._send_summaries(cfg, batch, time.monotonic() - started)
        self._maybe_cleanup_backups()
        return True

    def _init_watermark(self, cfg) -> None:
        """UIDVALIDITY 未见过的(首跑/邮箱重建)→ 水位按配置跳历史或从头。"""
        with SessionLocal() as db:
            state = get_or_create_state(db)
            validity = self._client.uidvalidity()
            if state.uidvalidity != validity:
                skip = cfg.first_run_skip_history or state.uidvalidity != 0
                state.uidvalidity = validity
                state.last_uid = self._client.max_uid() if skip else 0
                state.last_error = ""
                db.commit()
                logger.info(
                    "mail watermark init: validity=%s last_uid=%s", validity, state.last_uid
                )

    # ---- 单封邮件 ----
    def _process_message(self, msg: MailMessage, cfg) -> list[Outcome]:
        backup_dir = self._backup_message(msg)
        domain = msg.sender_addr.rsplit("@", 1)[-1].lower()
        allowed, reason = _sender_allowed(domain, cfg)
        # 白名单关+黑名单关 = 收一切;白名单开且空 = 拒收一切(无代码内默认域名)
        if not allowed:
            self._write_history(
                msg, "", "", "ignored", True,
                error=f"拒收({reason})", backup_dir=backup_dir,
            )
            self._client.mark_seen([msg.uid])
            return [Outcome(attachment="(无)", ignored=True, result_type="ignored")]
        outcomes: list[Outcome] = []
        if not msg.attachments:
            # 普通无附件邮件(QQ 系统通知/群邮件等)按忽略处理,不算失败、不触发回执告警
            self._write_history(
                msg, "", "", "ignored", True, error="无附件", backup_dir=backup_dir
            )
            outcomes.append(
                Outcome(attachment="(无附件)", result_type="ignored", ok=True, ignored=True)
            )
        for att in msg.attachments:
            outcomes.extend(self._process_attachment(att, msg, backup_dir))
        self._client.mark_seen([msg.uid])
        return outcomes

    def _backup_message(self, msg: MailMessage) -> str:
        day = datetime.now(UTC).strftime("%Y%m%d")
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", msg.message_id or f"uid{msg.uid}")
        rel = f"{day}/{safe_id}"
        d = self.backup_root / day / safe_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "raw.eml").write_bytes(msg.eml)
        for att in msg.attachments:
            (d / _safe_name(att.filename)).write_bytes(att.content)
        return rel

    def _write_history(
        self,
        msg: MailMessage,
        att_name: str,
        sha: str,
        rtype: str,
        ok: bool,
        ins: int = 0,
        upd: int = 0,
        error: str = "",
        backup_dir: str = "",
    ) -> None:
        with SessionLocal() as db:
            db.add(
                MailHistory(
                    message_id=msg.message_id[:512],
                    uid=msg.uid,
                    subject=msg.subject[:512],
                    sender=msg.sender_addr[:255],
                    received_at=msg.received_at,
                    attachment_name=att_name[:255],
                    sha256=sha,
                    result_type=rtype,
                    rows_inserted=ins,
                    rows_updated=upd,
                    status="success" if ok else "failed",
                    error_detail=error[:2000],
                    backup_dir=backup_dir[:255],
                )
            )
            db.commit()

    # ---- 单附件:防护上限 → 提取 Excel → 特征识别 → run_import(3 次退避重试) ----
    def _process_attachment(
        self, att: MailAttachment, msg: MailMessage, backup_dir: str
    ) -> list[Outcome]:
        name = _safe_name(att.filename)
        sha = hashlib.sha256(att.content).hexdigest()
        if len(att.content) > MAX_ATTACHMENT_BYTES:
            error = f"附件超过 {MAX_ATTACHMENT_BYTES // 1024 // 1024}MB 上限"
            self._write_history(msg, name, sha, "failed", False, error=error, backup_dir=backup_dir)
            return [Outcome(name, sha, "failed", ok=False, error=error)]
        try:
            files = _iter_excel_files(name, att.content)
        except Exception as exc:  # 解压失败不可重试
            error = f"{type(exc).__name__}: {exc}"
            self._write_history(msg, name, sha, "failed", False, error=error, backup_dir=backup_dir)
            return [Outcome(name, sha, "failed", ok=False, error=error[:300])]
        if not files:
            # 非 Excel 附件(pdf/图片等)按忽略处理,不打扰
            self._write_history(msg, name, sha, "ignored", True, backup_dir=backup_dir)
            return [Outcome(name, sha, "ignored", True, ignored=True)]
        return [self._import_one(fname, fbytes, msg, backup_dir) for fname, fbytes in files]

    def _import_one(
        self, fname: str, fbytes: bytes, msg: MailMessage, backup_dir: str
    ) -> Outcome:
        """单个 Excel:特征识别 → 去重 → run_import。"""
        sha = hashlib.sha256(fbytes).hexdigest()
        if not _is_imds_excel(fname):
            self._write_history(
                msg, fname, sha, "ignored", True,
                error="文件名未命中 IMDS 特征(imds/bsmv/跟踪表/camds)",
                backup_dir=backup_dir,
            )
            return Outcome(fname, sha, "ignored", True, ignored=True)
        with SessionLocal() as db:
            dup = db.execute(
                select(MailHistory.id).where(
                    MailHistory.sha256 == sha,
                    MailHistory.status == "success",
                    MailHistory.result_type.in_(["import"]),
                )
            ).scalar_one_or_none()
        if dup is not None:
            self._write_history(msg, fname, sha, "duplicate", True, backup_dir=backup_dir)
            return Outcome(fname, sha, "duplicate", True)
        last: Exception | None = None
        for attempt in range(RETRY_TIMES):  # run_import 按业务键 upsert 幂等,重放安全
            if attempt:
                self._retry_sleep(2 ** (attempt - 1))
            try:
                with SessionLocal() as db:
                    report = run_import(db, fbytes, fname, source="email", uploaded_by="mail")
                ins = sum(s.get("new", 0) for s in report["sheets"].values())
                upd = sum(s.get("upd", 0) for s in report["sheets"].values())
                self._write_history(
                    msg, fname, sha, "import", True, ins=ins, upd=upd, backup_dir=backup_dir
                )
                return Outcome(fname, sha, "import", True, inserted=ins, updated=upd)
            except Exception as exc:
                db.rollback()
                last = exc
        error = f"{type(last).__name__}: {last}"
        logger.warning("attachment %s failed after retries: %s", fname, error)
        self._write_history(msg, fname, sha, "failed", False, error=error, backup_dir=backup_dir)
        return Outcome(fname, sha, "failed", ok=False, error=error[:300])

    # ---- 汇总回执与告警(同地址防抖聚合) ----
    def _send_summaries(self, cfg, batch: dict[str, list[Outcome]], duration: float) -> None:
        """同地址防抖聚合:首封回执起等 N 秒;期间新回执并入并刷新等待;静默满 N 秒合并一封发出。

        - 全部回执统一延迟 <= N 秒 + 一个轮次(IDLE 15s/轮询兜底唤醒 flush);
        - 静默期不断被新回执打断则一直聚合,风暴收敛后一次发出;
        - 纯忽略(白名单拒收/无附件等)不回信。
        """
        now = time.monotonic()
        if cfg.summary_enabled and batch:
            for addr, outcomes in batch.items():
                real = [o for o in outcomes if not o.ignored]
                if not real:
                    continue
                self._pending_summaries.setdefault(addr, []).extend(
                    RenderRow(
                        o.attachment, self._type_label(o.result_type), o.ok, o.ignored,
                        o.inserted, o.updated, o.error,
                    )
                    for o in real
                )
                self._pending_last[addr] = now  # 新回执刷新等待计时
        if not cfg.summary_enabled:
            return
        # 空轮次也要 flush:静默期满的 pending 不依赖新邮件(IDLE 每 15s 唤醒一轮)
        for addr in list(self._pending_summaries.keys()):
            rows = self._pending_summaries.get(addr)
            if not rows:
                self._pending_summaries.pop(addr, None)
                self._pending_last.pop(addr, None)
                continue
            if now - self._pending_last.get(addr, now) < SUMMARY_DEBOUNCE_SECONDS:
                continue  # 静默期未满:继续等
            self._flush_summary(cfg, addr, rows, duration, now)

    def _flush_summary(self, cfg, addr: str, rows: list[RenderRow], duration: float, now: float) -> None:
        """把该地址 pending 的全部结果合并成一封回执发出;失败告警。"""
        self._pending_summaries.pop(addr, None)
        self._pending_last.pop(addr, None)
        shown = rows if len(rows) <= 10 else ([r for r in rows if not r.ok] or rows[:10])
        html, text = render_summary("IMDS Portal", duration, shown)
        subject = f"[IMDS Portal] 处理结果汇总 - {len(rows)} 个附件"
        try:
            self._sender_factory(cfg).send(addr, subject, html, text)
        except Exception:
            try:  # 重试 1 次,换新连接(老系统失败无痕迹,是坑)
                self._sender_factory(cfg).send(addr, subject, html, text)
            except Exception as exc:
                logger.error("summary to %s failed: %s", addr, exc)
                self._write_summary_failure(addr, subject, str(exc))
                self._send_alert(cfg, "汇总回执发送失败", f"收件人 {addr}\n{exc}")
                return
        failed = [r for r in rows if not r.ok]
        if failed:
            detail = "\n".join(f"{r.name}: {r.error}" for r in failed)
            self._send_alert(cfg, "附件处理失败", detail)

    def _write_summary_failure(self, addr: str, subject: str, error: str) -> None:
        with SessionLocal() as db:
            db.add(
                MailHistory(
                    message_id="",
                    uid=0,
                    subject=subject[:512],
                    sender=addr[:255],
                    attachment_name=f"[回执发送失败->{addr}]"[:255],
                    result_type="failed",
                    status="failed",
                    error_detail=error[:2000],
                )
            )
            db.commit()

    def _send_alert(self, cfg, title: str, detail: str) -> None:
        recipients = parse_json_list(cfg.alert_recipients)
        if not recipients:
            return
        try:
            sender = self._sender_factory(cfg)
        except Exception as exc:
            logger.error("alert sender build failed: %s", exc)
            return
        html, text = render_alert("IMDS Portal", title, detail)
        for to in recipients:
            try:
                sender.send(to, f"[IMDS Portal] {title}", html, text)
            except Exception:
                logger.exception("alert to %s failed", to)

    @staticmethod
    def _type_label(rtype: str) -> str:
        return {
            "import": "Excel 导入",
            "duplicate": "重复",
            "ignored": "忽略",
            "failed": "失败",
        }.get(rtype, rtype)

    def _maybe_cleanup_backups(self) -> None:
        now = time.monotonic()
        if now - self._last_cleanup < CLEANUP_INTERVAL_SECONDS:
            return
        self._last_cleanup = now
        root = self.backup_root
        if not root.is_dir():
            return
        cutoff = datetime.now(UTC) - timedelta(days=BACKUP_RETENTION_DAYS)
        for child in root.iterdir():
            try:
                day = datetime.strptime(child.name, "%Y%m%d").replace(tzinfo=UTC)
            except ValueError:
                continue
            if day < cutoff:
                shutil.rmtree(child, ignore_errors=True)
