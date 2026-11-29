# -*- coding: utf-8 -*-
"""完整列的最终验证 Excel(模块号+状态+IMDS号)。"""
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

wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "状态", "IMDS号", "提交日期", "提交重量"])
ws.append(["30MMAILTEST03", "MAIL-TEST", "已被接受的", "1170105761/2", "28.11.2026", "42.0"])
buf = io.BytesIO()
wb.save(buf)

m = EmailMessage()
m["Subject"] = "[测试] 完整列最终验证"
m["From"] = email
m["To"] = email
m["Date"] = formatdate(localtime=False)
m["Message-ID"] = "<mail-smoke-e2e-003@foxmail.com>"
m.set_content("模块 30MMAILTEST03,IMDS 1170105761/2,状态 已被接受的")
m.add_attachment(
    buf.getvalue(), maintype="application", subtype="octet-stream", filename="IMDS跟踪表-完整.xlsx"
)

import imaplib

imap = imaplib.IMAP4_SSL(imap_host, imap_port)
imap.login(email, auth)
resp, data = imap.append("INBOX", "(\\Seen)", None, m.as_bytes())
print("append:", resp)
imap.logout()
print("DONE")
