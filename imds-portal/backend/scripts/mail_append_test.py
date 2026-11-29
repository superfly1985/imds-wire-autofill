# -*- coding: utf-8 -*-
"""IMAP APPEND 投递测试邮件(SMTP 被限流时的替代投递方式),在服务器跑。"""
import io
import sys
from email.message import EmailMessage
from email.utils import formatdate

sys.path.insert(0, "/srv/imds/backend")

from openpyxl import Workbook

from app.core.db import SessionLocal
from app.models import MailConfig
from app.services.mail_crypto import decrypt_auth_code

with SessionLocal() as db:
    row = db.get(MailConfig, 1)
    email = row.email
    auth = decrypt_auth_code(row.auth_code_enc)
    imap_host, imap_port = row.imap_host, row.imap_port

# 造最小 FAW-IMDS 测试 Excel
wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "IMDS号", "提交状态", "提交日期", "提交重量"])
ws.append(["30MMAILTEST01", "MAIL-TEST", "1170105761/1", "已被接受的", "28.11.2026", "36.5"])
buf = io.BytesIO()
wb.save(buf)

msg = EmailMessage()
msg["Subject"] = "[测试] IMAP投递-收信导入验证"
msg["From"] = email
msg["To"] = email
msg["Date"] = formatdate(localtime=False)
msg["Message-ID"] = "<mail-smoke-append-001@foxmail.com>"
msg.set_content("附件为最小 FAW-IMDS 跟踪表(模块 30MMAILTEST01),应触发导入并回执。")
msg.add_attachment(
    buf.getvalue(),
    maintype="application",
    subtype="octet-stream",
    filename="IMDS跟踪表-测试.xlsx",
)

import imaplib

imap = imaplib.IMAP4_SSL(imap_host, imap_port)
imap.login(email, auth)
resp, data = imap.append(
    "INBOX", "(\\Seen)", None, msg.as_bytes()
)
print("append:", resp, data)
imap.logout()
print("DONE")
