#!/usr/bin/env bash
# fix_status.sh — 部署状态映射修复 + 重新导入跟踪表修复存量 + 验证筛选计数
set -euo pipefail
cd /root/imds
rm -rf frontend backend deploy
tar -xzf fix-status.tgz -C .
rm fix-status.tgz
rsync -a --delete frontend/dist/ /var/www/imds/ && chown -R nginx:nginx /var/www/imds
rsync -a /root/imds/backend/ /srv/imds/backend/ --exclude data --exclude .venv
chown -R imds:imds /srv/imds
systemctl restart imds
sleep 2
curl -s http://127.0.0.1:9223/api/system/health; echo

# 重新导入两份文件(BSMV 补种映射无影响;TRACK upsert 修复存量状态)
BASE=https://imds.ksdch.cn
CJ=/tmp/ck2.txt
curl -s -c "$CJ" -o /dev/null -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"account":"ADMIN","password":"vonzeus01"}'
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/416-2 BSMV.xlsx' -o /dev/null -w 'BSMV import: %{http_code}\n'
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/IMDS状态跟踪表.xlsx' -o /dev/null -w 'TRACK import: %{http_code}\n'
rm -f "$CJ"

# 状态分布 + 筛选计数验证
cd /srv/imds/backend && .venv/bin/python - << 'PYEOF'
import sqlite3
con = sqlite3.connect('/srv/imds/data/imds.sqlite3')
print('status_dict rows:', con.execute('SELECT COUNT(*) FROM status_dict').fetchone()[0])
print('latest flow status distribution:')
for r in con.execute("SELECT status_std, COUNT(*) FROM imds_flows WHERE is_latest=1 GROUP BY status_std"):
    print(' ', r)
PYEOF
