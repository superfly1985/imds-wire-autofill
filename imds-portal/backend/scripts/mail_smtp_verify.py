# -*- coding: utf-8 -*-
"""SMTP 解除限流后的完整闭环验证:SMTP 发带附件邮件 → 收取导入 → 回执。"""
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
    smtp_host, smtp_port, sec = row.smtp_host, row.smtp_port, row.smtp_security

wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "状态", "IMDS号", "提交日期", "提交重量"])
ws.append(["30MMAILTEST04", "MAIL-TEST", "处理中", "1170105761/3", "29.11.2026", "43.8"])
buf = io.BytesIO()
wb.save(buf)

m = EmailMessage()
m["Subject"] = "[测试] SMTP解除限流后闭环验证"
m["From"] = email
m["To"] = email
m["Date"] = formatdate(localtime=False)
m["Message-ID"] = "<mail-smoke-final-004@foxmail.com>"
m.set_content("模块 30MMAILTEST04,IMDS 1170105761/3,状态 处理中")
m.add_attachment(
    buf.getvalue(), maintype="application", subtype="octet-stream", filename="IMDS跟踪表-闭环.xlsx"
)

import smtplib

if sec == "ssl":
    smtp = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30)
else:
    smtp = smtplib.SMTP(smtp_host, smtp_port, timeout=30)
    smtp.starttls()
smtp.login(email, auth)
smtp.sendmail(email, [email], m.as_string())
smtp.quit()
print("sent via SMTP ->", email)
print("DONE")
