# -*- coding: utf-8 -*-
"""云端邮件收发导入全链路测试(服务器上跑):
1. 白名单加 foxmail.com/qq.com
2. 造最小 FAW-IMDS 测试 Excel(一行流水)
3. 用配置的授权码经 SMTP 把带附件邮件发到 meta-qa@foxmail.com
4. 发 SMTP 纯文本测试邮件(验证 smtp-test 同通道)
之后由外部触发 poll-now 并核对 history。
"""
import json
import sys

sys.path.insert(0, "/srv/imds/backend")

# ---- 1. 配置白名单 ----
import urllib.request

BASE = "http://127.0.0.1:9223"


def api(path, data=None, method="GET", cookie=None):
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Content-Type", "application/json")
    if cookie:
        req.add_header("Cookie", cookie)
    body = json.dumps(data).encode() if data is not None else None
    try:
        with urllib.request.urlopen(req, body) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("API ERR", path, e.code, e.read().decode()[:300])
        sys.exit(1)


# 登录
import http.cookiejar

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

cfg = api("/api/mail/config", cookie=cookie)
wl = set(cfg["whitelist"]) | {"foxmail.com", "qq.com"}
cfg["whitelist"] = sorted(wl)
cfg["auth_code"] = ""  # 留空不修改授权码
api("/api/mail/config", data=cfg, method="PUT", cookie=cookie)
print("whitelist:", cfg["whitelist"])

# ---- 2. 造测试 Excel ----
import io

from openpyxl import Workbook

wb = Workbook()
ws = wb.active
ws.title = "FAW-IMDS"
ws.append(["大众模块号", "项目", "IMDS号", "提交状态", "提交日期", "提交重量"])
ws.append(["30MTESTMAILZZ", "MAIL-TEST", "1170105761/1", "已被接受的", "28.11.2026", "36.5"])
buf = io.BytesIO()
wb.save(buf)
xlsx_bytes = buf.getvalue()
print("test xlsx bytes:", len(xlsx_bytes))

# ---- 3. SMTP 发带附件邮件给自己 ----
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import MailConfig
from app.services.mail_crypto import decrypt_auth_code

with SessionLocal() as db:
    row = db.get(MailConfig, 1)
    email = row.email
    auth = decrypt_auth_code(row.auth_code_enc)
    smtp_host, smtp_port, sec = row.smtp_host, row.smtp_port, row.smtp_security

from email.message import EmailMessage

msg = EmailMessage()
msg["Subject"] = "[测试] IMDS跟踪表邮件导入全链路验证"
msg["From"] = email
msg["To"] = email
msg.set_content("自动化测试:附件为最小 FAW-IMDS 跟踪表,应触发导入并回执。")
msg.add_attachment(
    xlsx_bytes,
    maintype="application",
    subtype="octet-stream",
    filename="IMDS跟踪表-测试.xlsx",
)
import smtplib

if sec == "ssl":
    smtp = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30)
else:
    smtp = smtplib.SMTP(smtp_host, smtp_port, timeout=30)
    smtp.starttls()
smtp.login(email, auth)
smtp.sendmail(email, [email], msg.as_string())
smtp.quit()
print("attachment mail sent ->", email)

# ---- 4. 纯文本 SMTP 测试(验证 smtp-test 通道) ----
r = api("/api/mail/smtp-test", data={"to": email}, method="POST", cookie=cookie)
print("smtp-test:", r)
print("ALL_SENT_OK")
