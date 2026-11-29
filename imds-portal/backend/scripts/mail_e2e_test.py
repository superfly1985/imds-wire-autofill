# -*- coding: utf-8 -*-
"""修复后端到端验证:1 封带附件(状态列名正确) + 1 封无附件,IMAP APPEND 投递。"""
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


def make_msg(subject, mid, xlsx=None):
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = email
    m["To"] = email
    m["Date"] = formatdate(localtime=False)
    m["Message-ID"] = mid
    m.set_content("端到端验证")
    if xlsx:
        m.add_attachment(
            xlsx, maintype="application", subtype="octet-stream", filename="IMDS跟踪表-验证.xlsx"
        )
    return m.as_bytes()


# 1) 带附件:状态列名用真实列名"状态"
wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "状态", "提交日期", "提交重量"])
ws.append(["30MMAILTEST02", "MAIL-TEST", "已被接受的", "28.11.2026", "40.2"])
buf = io.BytesIO()
wb.save(buf)

# 2) 无附件纯文本
m1 = make_msg("[测试] 带附件验证", "<mail-smoke-e2e-001@foxmail.com>", buf.getvalue())
m2 = make_msg("[测试] 无附件验证(应忽略)", "<mail-smoke-e2e-002@foxmail.com>")

import imaplib

imap = imaplib.IMAP4_SSL(imap_host, imap_port)
imap.login(email, auth)
for raw in (m1, m2):
    resp, data = imap.append("INBOX", "(\\Seen)", None, raw)
    print("append:", resp)
imap.logout()
print("DONE")
