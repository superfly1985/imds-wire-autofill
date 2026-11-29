#!/usr/bin/env bash
# verify_import.sh — M2 导入功能云端验收(ADMIN 登录 → 传两份真实 Excel → 查库统计)
set -euo pipefail
BASE=https://imds.ksdch.cn
CJ=/tmp/imds-cookies.txt

code=$(curl -s -c "$CJ" -o /dev/null -w '%{http_code}' -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"account":"ADMIN","password":"vonzeus01"}')
echo "login: $code"

echo "--- import BSMV ---"
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/416-2 BSMV.xlsx' \
  | python3 -c 'import json,sys;d=json.load(sys.stdin);print(json.dumps({k:d.get(k) for k in ("batch_id","sheets","warn_rows","error_rows","errors")},ensure_ascii=False))'

echo "--- import TRACK ---"
curl -s -b "$CJ" -X POST "$BASE/api/import" -F 'file=@/tmp/IMDS状态跟踪表.xlsx' \
  | python3 -c 'import json,sys;d=json.load(sys.stdin);print(json.dumps({k:d.get(k) for k in ("batch_id","sheets","warn_rows","error_rows","errors")},ensure_ascii=False))'

echo "--- db stats ---"
cd /srv/imds/backend && .venv/bin/python - << 'PYEOF'
import sqlite3
con = sqlite3.connect('/srv/imds/data/imds.sqlite3')
for table in ('projects', 'modules', 'bom_parts', 'terminal_specs', 'imds_flows', 'status_dict', 'org_codes', 'import_batches'):
    n = con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    print(f'{table}: {n}')
row = con.execute("SELECT module_no_norm, name_cn, vehicle_type, weight_g FROM modules WHERE module_no_norm='30G971558AB'").fetchone()
print('sample module:', row)
rows = con.execute("SELECT imds_main, imds_version, status_std, date_submitted, date_approved, source, is_latest FROM imds_flows WHERE module_no_norm='30G971558AB' ORDER BY imds_main, imds_version").fetchall()
print('sample flows:')
for r in rows:
    print(' ', r)
PYEOF
rm -f "$CJ"
echo "verify done"
