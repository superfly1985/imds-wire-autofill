"""DNSPod 加/查 A 记录(腾讯云 dnspod API, TC3-HMAC-SHA256)。

用法:
  python dnspod_record.py --config ~/.apikey/tencentcloud.env \
      --domain ksdch.cn --sub imds --value 49.232.199.131

已存在同名 A 记录时直接跳过(幂等)。凭据文件格式 KEY=VALUE 行,
需要 TENCENTCLOUD_SECRET_ID / TENCENTCLOUD_SECRET_KEY。
"""

import argparse
import datetime
import hashlib
import hmac
import json
import os
import sys
import urllib.request

SERVICE = "dnspod"
HOST = "dnspod.tencentcloudapi.com"
VERSION = "2021-03-23"


def load_env(path: str) -> dict:
    env = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def tc3_request(action: str, params: dict, secret_id: str, secret_key: str) -> dict:
    now = datetime.datetime.now(datetime.timezone.utc)
    timestamp = int(now.timestamp())
    date = now.strftime("%Y-%m-%d")
    payload = json.dumps(params, separators=(",", ":"), sort_keys=True)

    canonical = (
        "POST\n/\n\n"
        f"content-type:application/json\nhost:{HOST}\n\n"
        "content-type;host\n" + hashlib.sha256(payload.encode()).hexdigest()
    )
    scope = f"{date}/{SERVICE}/tc3_request"
    string_to_sign = (
        "TC3-HMAC-SHA256\n" + str(timestamp) + "\n" + scope + "\n"
        + hashlib.sha256(canonical.encode()).hexdigest()
    )

    def _hmac(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()

    k_date = _hmac(("TC3" + secret_key).encode(), date)
    k_service = _hmac(k_date, SERVICE)
    k_signing = _hmac(k_service, "tc3_request")
    signature = hmac.new(k_signing, string_to_sign.encode(), hashlib.sha256).hexdigest()

    headers = {
        "Authorization": (
            f"TC3-HMAC-SHA256 Credential={secret_id}/{scope}, "
            f"SignedHeaders=content-type;host, Signature={signature}"
        ),
        "Content-Type": "application/json",
        "X-TC-Action": action,
        "X-TC-Version": VERSION,
        "X-TC-Timestamp": str(timestamp),
        "Host": HOST,
    }
    req = urllib.request.Request(
        f"https://{HOST}/", data=payload.encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--domain", required=True, help="主域名,如 ksdch.cn")
    ap.add_argument("--sub", required=True, help="子域名前缀,如 imds")
    ap.add_argument("--value", required=True, help="A 记录指向的 IP")
    ap.add_argument("--ttl", type=int, default=600)
    args = ap.parse_args()

    env = load_env(args.config)
    secret_id = env.get("TENCENTCLOUD_SECRET_ID") or os.environ.get("TENCENTCLOUD_SECRET_ID", "")
    secret_key = env.get("TENCENTCLOUD_SECRET_KEY") or os.environ.get("TENCENTCLOUD_SECRET_KEY", "")
    if not secret_id or not secret_key:
        print("ERROR: 缺少 TENCENTCLOUD_SECRET_ID/KEY", file=sys.stderr)
        return 2

    listed = tc3_request(
        "DescribeRecordList",
        {"Domain": args.domain, "Name": args.sub, "RecordType": "A"},
        secret_id,
        secret_key,
    )
    resp_block = listed.get("Response", {})
    if resp_block.get("RecordList"):
        print(f"SKIP: {args.sub}.{args.domain} A 记录已存在:")
        for rec in resp_block["RecordList"]:
            print(f"  {rec['Name']} -> {rec['Value']} (ttl={rec.get('TTL')}, status={rec.get('Status')})")
        return 0

    created = tc3_request(
        "CreateRecord",
        {
            "Domain": args.domain,
            "SubDomain": args.sub,
            "RecordType": "A",
            "RecordLine": "默认",
            "Value": args.value,
            "TTL": args.ttl,
        },
        secret_id,
        secret_key,
    )
    if created.get("Response", {}).get("RecordId"):
        rid = created["Response"]["RecordId"]
        print(f"OK: 已创建 {args.sub}.{args.domain} A -> {args.value} (RecordId={rid})")
        return 0
    print(f"ERROR: {json.dumps(created, ensure_ascii=False)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
