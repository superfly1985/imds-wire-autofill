#!/usr/bin/env python3
"""First-time DV certificate issuance for cs.meta-qa.cn via Tencent Cloud SSL API.

One-off workstation tool (deploy standard §bootstrap step 6-7): applies a free
DV certificate (PackageType 83, DNS_AUTO), polls until issued, downloads the
Nginx pair into --out-dir. Renewal afterwards is handled on the server by
cs-tencent-cert-renew.py with the certificate id recorded in /etc/cs/tencentcloud.env.

Usage:
  python deploy/certificates/cs-tencent-cert-apply.py \
      --config "C:/Users/X16 PLUS/.apikey/tencentcloud.env" --out-dir .tmp/cs-cert
Config keys used: TENCENTCLOUD_SECRET_ID, TENCENTCLOUD_SECRET_KEY; optional
CS_DOMAIN (default cs.meta-qa.cn).
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SSL_HOST = "ssl.tencentcloudapi.com"
SSL_SERVICE = "ssl"
SSL_VERSION = "2019-12-05"
POLL_INTERVAL = 10
POLL_TIMEOUT = 600


def load_config(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        if sep and key:
            values[key.strip()] = value.strip()
    missing = [k for k in ("TENCENTCLOUD_SECRET_ID", "TENCENTCLOUD_SECRET_KEY") if not values.get(k)]
    if missing:
        raise SystemExit(f"missing config keys: {', '.join(missing)}")
    return values


class TencentSslApi:
    def __init__(self, secret_id: str, secret_key: str) -> None:
        self.secret_id = secret_id
        self.secret_key = secret_key

    def request(self, action: str, payload: dict[str, object]) -> dict[str, object]:
        timestamp = int(time.time())
        payload_text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
        payload_hash = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()
        canonical_headers = f"content-type:application/json; charset=utf-8\nhost:{SSL_HOST}\n"
        signed_headers = "content-type;host"
        canonical_request = f"POST\n/\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        date = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")
        credential_scope = f"{date}/{SSL_SERVICE}/tc3_request"
        string_to_sign = "\n".join((
            "TC3-HMAC-SHA256",
            str(timestamp),
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ))
        secret_date = hmac.new(f"TC3{self.secret_key}".encode(), date.encode(), hashlib.sha256).digest()
        secret_service = hmac.new(secret_date, SSL_SERVICE.encode(), hashlib.sha256).digest()
        secret_signing = hmac.new(secret_service, b"tc3_request", hashlib.sha256).digest()
        signature = hmac.new(secret_signing, string_to_sign.encode(), hashlib.sha256).hexdigest()
        authorization = (
            "TC3-HMAC-SHA256 "
            f"Credential={self.secret_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        request = urllib.request.Request(
            f"https://{SSL_HOST}/",
            data=payload_text.encode("utf-8"),
            headers={
                "Authorization": authorization,
                "Content-Type": "application/json; charset=utf-8",
                "Host": SSL_HOST,
                "X-TC-Action": action,
                "X-TC-Timestamp": str(timestamp),
                "X-TC-Version": SSL_VERSION,
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            decoded = json.load(response)
        body = decoded.get("Response", {})
        error = body.get("Error")
        if error:
            raise SystemExit(f"API error {error.get('Code')}: {error.get('Message')}")
        return body


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--domain", default="cs.meta-qa.cn")
    args = parser.parse_args()

    cfg = load_config(args.config)
    api = TencentSslApi(cfg["TENCENTCLOUD_SECRET_ID"], cfg["TENCENTCLOUD_SECRET_KEY"])

    # 资格/配额核查(标准 §6):免费 DV 配额
    resp = api.request("DescribeCertificates", {"Offset": 0, "Limit": 100})
    certs = resp.get("Certificates") or []
    same_domain = [c for c in certs if args.domain in str(c.get("SubjectAltName", [])) and c.get("Status") == "1"]
    if same_domain:
        print(f"已存在 {args.domain} 的有效证书:{same_domain[0]['CertificateId']};不重复申请")
        cert_id = same_domain[0]["CertificateId"]
    else:
        apply_resp = api.request("ApplyCertificate", {
            "DvAuthMethod": "DNS_AUTO",
            "DomainName": args.domain,
            "PackageType": "83",
            "ValidityPeriod": "3",
            "CsrEncryptAlgo": "RSA",
        })
        cert_id = str(apply_resp["CertificateId"])
        print(f"申请已提交: {cert_id} (DNS_AUTO 免费DV)")

    deadline = time.time() + POLL_TIMEOUT
    while True:
        detail = api.request("DescribeCertificateDetail", {"CertificateId": cert_id})
        status = detail.get("Status")
        print(f"  状态: {status} ({detail.get('StatusMsg', '')})")
        if status == 1:
            break
        if time.time() > deadline:
            raise SystemExit(f"等待签发超时({POLL_TIMEOUT}s);稍后重跑本脚本即可续查 {cert_id}")
        time.sleep(POLL_INTERVAL)

    zip_bytes_resp = api.request("DownloadCertificate", {"CertificateId": cert_id})
    zip_path = Path(args.out_dir) / f"{args.domain}.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    import base64

    content = zip_bytes_resp["Content"]
    if isinstance(content, str):
        content = base64.b64decode(content)
    zip_path.write_bytes(bytes(content))
    out_crt = Path(args.out_dir) / "fullchain.pem"
    out_key = Path(args.out_dir) / "privkey.pem"
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        crt = [n for n in names if n.startswith("Nginx/") and n.endswith("_bundle.crt") and args.domain in n]
        key = [n for n in names if n.startswith("Nginx/") and n.endswith(".key") and args.domain in n]
        if len(crt) != 1 or len(key) != 1:
            raise SystemExit(f"证书包内容异常: {names}")
        out_crt.write_bytes(zf.read(crt[0]))
        out_key.write_bytes(zf.read(key[0]))
    zip_path.unlink()
    print(f"完成: certificate_id={cert_id}")
    print(f"  {out_crt}")
    print(f"  {out_key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
