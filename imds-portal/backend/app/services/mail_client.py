"""IMAP/SMTP 客户端:worker 与 API 只依赖这里的接口与实现;测试注入 fake。

移植自 70.Config_Search_Ref。imaplib 全程 UID 维度(search/fetch/store,IDLE 亦然),
标已读用 UID STORE(老系统 uid/seq 混用标错邮件,是修掉的坑之一)。
"""

from __future__ import annotations

import email as email_lib
import imaplib
import re
import smtplib
import time
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr, parsedate_to_datetime


@dataclass
class MailAttachment:
    filename: str
    content: bytes


@dataclass
class MailMessage:
    uid: int
    message_id: str
    subject: str
    sender: str
    sender_addr: str
    received_at: datetime | None
    eml: bytes
    attachments: list[MailAttachment] = field(default_factory=list)


def parse_eml(raw: bytes, uid: int) -> MailMessage:
    msg = email_lib.message_from_bytes(raw, policy=policy.default)
    try:
        received_at = parsedate_to_datetime(msg.get("Date"))
    except (TypeError, ValueError):
        received_at = None
    attachments: list[MailAttachment] = []
    for part in msg.iter_attachments():
        if part.get_content_disposition() != "attachment":
            continue
        payload = part.get_payload(decode=True) or b""
        attachments.append(
            MailAttachment(filename=part.get_filename() or "unnamed", content=payload)
        )
    return MailMessage(
        uid=uid,
        message_id=str(msg.get("Message-ID", "")).strip(),
        subject=str(msg.get("Subject", "")),
        sender=str(msg.get("From", "")),
        sender_addr=parseaddr(str(msg.get("From", "")))[1],
        received_at=received_at,
        eml=raw,
        attachments=attachments,
    )


class ImapClient:
    """imaplib 封装:QQ 等服务商如要求客户端自报身份,connect 前发可选 IMAP ID。"""

    def __init__(self, host: str, port: int, user: str, auth_code: str, id_params: str = ""):
        self.host, self.port, self.user, self.auth_code = host, port, user, auth_code
        self.id_params = id_params
        self._imap: imaplib.IMAP4 | None = None
        self._tag = 0

    def connect(self) -> None:
        self._imap = imaplib.IMAP4_SSL(self.host, self.port)
        if self.id_params:
            try:
                self._imap.xatom("ID", self.id_params)
            except Exception:  # 服务器不支持 ID 不致命
                pass
        self._imap.login(self.user, self.auth_code)
        self._imap.select("INBOX")

    def capabilities(self) -> set[str]:
        assert self._imap
        return {str(c).upper() for c in (self._imap.capabilities or ())}

    def uidvalidity(self) -> int:
        assert self._imap
        typ, data = self._imap.status("INBOX", "(UIDVALIDITY)")
        m = re.search(rb"UIDVALIDITY\s+(\d+)", data[0] or b"")
        return int(m.group(1)) if m else 0

    def max_uid(self) -> int:
        assert self._imap
        typ, data = self._imap.uid("search", None, "ALL")
        ids = data[0].split() if data and data[0] else []
        return int(ids[-1]) if ids else 0

    def fetch_since(self, after_uid: int, limit: int) -> list[MailMessage]:
        assert self._imap
        typ, data = self._imap.uid("search", None, f"UID {after_uid + 1}:*")
        ids = sorted(int(x) for x in (data[0].split() if data and data[0] else []))
        ids = [u for u in ids if u > after_uid][:limit]  # RFC:x:* 恒含最后一封,须过滤
        out: list[MailMessage] = []
        for uid in ids:
            typ, fdata = self._imap.uid("fetch", str(uid), "(BODY.PEEK[])")
            raw = b"".join(p[1] for p in fdata if isinstance(p, tuple))
            out.append(parse_eml(raw, uid))
        return out

    def mark_seen(self, uids: list[int]) -> None:
        if not uids:
            return
        assert self._imap
        self._imap.uid("store", ",".join(map(str, uids)), "+FLAGS", "(\\Seen)")

    def unread_count(self) -> int:
        assert self._imap
        typ, data = self._imap.search(None, "UNSEEN")
        return len(data[0].split()) if data and data[0] else 0

    def idle_wait(self, seconds: int) -> bool:
        """进 IDLE 等推送,最多 seconds 秒;返回是否收到新邮件动静。不支持返回 False。"""
        if self._imap is None or "IDLE" not in self.capabilities():
            return False
        self._tag += 1
        tag = f"W{self._tag}".encode()
        sock = self._imap.sock
        got = False
        try:
            sock.settimeout(15)
            self._imap.send(tag + b" IDLE\r\n")
            line = self._imap.readline()
            if not line.startswith(b"+"):
                return False
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                sock.settimeout(max(1, deadline - time.monotonic()))
                try:
                    line = self._imap.readline()
                except (TimeoutError, OSError):
                    break  # 窗口到点
                if b"EXISTS" in line:
                    got = True
                    break
        finally:
            try:
                self._imap.send(b"DONE\r\n")
                sock.settimeout(15)
                while True:
                    line = self._imap.readline()
                    if not line or line.startswith(tag):
                        break
            except OSError:
                pass
        return got

    def close(self) -> None:
        if self._imap is not None:
            try:
                self._imap.logout()
            except Exception:
                pass
            self._imap = None


class SmtpSender:
    def __init__(self, host: str, port: int, security: str, user: str, auth_code: str):
        self.host, self.port, self.security = host, port, security
        self.user, self.auth_code = user, auth_code

    def send(self, to: str, subject: str, html: str, text: str) -> None:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = self.user
        msg["To"] = to
        msg.attach(MIMEText(text, "plain", "utf-8"))
        msg.attach(MIMEText(html, "html", "utf-8"))
        if self.security == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(self.host, self.port, timeout=20)
        else:
            smtp = smtplib.SMTP(self.host, self.port, timeout=20)
            smtp.starttls()
        try:
            smtp.login(self.user, self.auth_code)
            smtp.sendmail(self.user, [to], msg.as_string())
        finally:
            try:
                smtp.quit()
            except Exception:
                # quit 失败(连接已被服务器断开等)不得掩盖 login/sendmail 的真实错误
                pass
