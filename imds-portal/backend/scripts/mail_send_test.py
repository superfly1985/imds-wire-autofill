# -*- coding: utf-8 -*-
"""关白名单 + 发带附件测试邮件(收发导入链路验证,在服务器跑)。"""
import http.cookiejar
import io
import json
import smtplib
import sys
import urllib.request
from email.message import EmailMessage

sys.path.insert(0, "/srv/imds/backend")
BASE = "http://127.0.0.1:9223"

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
req = urllib.request.Request(
    BASE + "/api/auth/login",
    data=json.dumps({"account": "ADMIN", "password": "vonzeus01"}).encode(),
    method="POST",
)
req.add_header("Content-Type", "application/json")
opener.open(req)
cookie = "; ".join(f"{c.name}={c.value}" for c in cj)


def api(path, data=None, method="GET"):
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Cookie", cookie)
    body = json.dumps(data).encode() if data is not None else None
    with urllib.request.urlopen(req, body) as r:
        return json.loads(r.read())


# 1) 关白名单(黑名单保持关)
cfg = api("/api/mail/config")
cfg["whitelist_enabled"] = False
cfg["blacklist_enabled"] = False
cfg["auth_code"] = ""
api("/api/mail/config", data=cfg, method="PUT")
out = api("/api/mail/config")
print("whitelist_enabled:", out["whitelist_enabled"], "| blacklist_enabled:", out["blacklist_enabled"])

# 2) 造最小 FAW-IMDS 测试 Excel(一行新流水,模块号带时间戳防重)
from openpyxl import Workbook

wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "IMDS号", "提交状态", "提交日期", "提交重量"])
ws.append(["30MMAILTEST01", "MAIL-TEST", "1170105761/1", "已被接受的", "28.11.2026", "36.5"])
buf = io.BytesIO()
wb.save(buf)
xlsx_bytes = buf.getvalue()

# 3) 用配置的授权码经 SMTP 发带附件邮件给自己
from app.core.db import SessionLocal
from app.models import MailConfig
from app.services.mail_crypto import decrypt_auth_code

with SessionLocal() as db:
    row = db.get(MailConfig, 1)
    email = row.email
    auth = decrypt_auth_code(row.auth_code_enc)
    smtp_host, smtp_port, sec = row.smtp_host, row.smtp_port, row.smtp_security

msg = EmailMessage()
msg["Subject"] = "[测试] 黑白名单改造后收发导入验证"
msg["From"] = email
msg["To"] = email
msg.set_content("附件为最小 FAW-IMDS 跟踪表(模块 30MMAILTEST01),应触发导入并回执。")
msg.add_attachment(
    xlsx_bytes, maintype="application", subtype="octet-stream", filename="IMDS跟踪表-测试.xlsx"
)
if sec == "ssl":
    smtp = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30)
else:
    smtp = smtplib.SMTP(smtp_host, smtp_port, timeout=30)
    smtp.starttls()
smtp.login(email, auth)
smtp.sendmail(email, [email], msg.as_string())
smtp.quit()
print("attachment mail sent ->", email)
print("DONE")
