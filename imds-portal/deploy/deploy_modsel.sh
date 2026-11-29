#!/usr/bin/env bash
# deploy_modsel.sh — 同步代码 + 重启 + 验证 module-nos 端点(幂等)
set -euo pipefail
cd /root/imds
rm -rf frontend backend
tar -xzf fe-modsel.tgz -C .
rm fe-modsel.tgz
rsync -a --delete frontend/dist/ /var/www/imds/ && chown -R nginx:nginx /var/www/imds
rsync -a /root/imds/backend/ /srv/imds/backend/ --exclude data --exclude .venv
chown -R imds:imds /srv/imds
systemctl restart imds
sleep 2
curl -s http://127.0.0.1:9223/api/system/health; echo
CJ=/tmp/ck5.txt
curl -s -c "$CJ" -o /dev/null -X POST https://imds.ksdch.cn/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"account":"ADMIN","password":"vonzeus01"}'
curl -s -b "$CJ" https://imds.ksdch.cn/api/module-nos | python3 -c 'import json,sys;d=json.load(sys.stdin);print("module-nos:",d["total" in d and len(d["items"]) or 0],"items; first:",d["items"][0] if d["items"] else None)'
rm -f "$CJ"
