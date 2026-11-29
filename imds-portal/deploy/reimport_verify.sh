#!/usr/bin/env bash
# reimport_verify.sh — 重新导入跟踪表修复存量状态 + 验证(幂等,可重复跑)
set -euo pipefail
BASE=https://imds.ksdch.cn
CJ=/tmp/ck3.txt
curl -s -c "$CJ" -o /dev/null -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"account":"ADMIN","password":"vonzeus01"}'
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/416-2 BSMV.xlsx' -o /dev/null -w 'BSMV import: %{http_code}\n'
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/IMDS状态跟踪表.xlsx' -o /dev/null -w 'TRACK import: %{http_code}\n'
rm -f "$CJ"
cd /srv/imds/backend && .venv/bin/python - << 'PYEOF'
import sqlite3
con = sqlite3.connect('/srv/imds/data/imds.sqlite3')
print('status_dict rows:', con.execute('SELECT COUNT(*) FROM status_dict').fetchone()[0])
print('latest flow status distribution:')
for r in con.execute("SELECT status_std, COUNT(*) FROM imds_flows WHERE is_latest=1 GROUP BY status_std"):
    print(' ', r)
print('import_batches:', con.execute('SELECT COUNT(*) FROM import_batches').fetchone()[0])
PYEOF
