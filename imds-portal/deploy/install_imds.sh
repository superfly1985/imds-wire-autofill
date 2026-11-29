#!/usr/bin/env bash
# install_imds.sh — IMDS Portal 首次安装(服务器上以 root 跑)
# 形状参考 70.Config_Search_Ref 首次部署流程 + 54.MetaPortal 部署规范。
# 幂等:各步骤可重复执行;上传物在 /root/imds/{backend,frontend/dist,deploy}。
# 用法: nohup bash /root/imds/deploy/install_imds.sh > /root/imds/install.log 2>&1 &
set -euo pipefail

REL=/root/imds
SRV=/srv/imds
WWW=/var/www/imds
ETC=/etc/imds
PORT=9223

log() { echo "[$(date '+%F %T')] $*"; }

# 1) 用户与目录
if ! id imds >/dev/null 2>&1; then
  useradd -r -s /sbin/nologin imds
  log "user imds created"
fi
mkdir -p "$SRV"/{backend,data,python} "$WWW" "$ETC"/certs "$SRV/backups"
log "dirs ready"

# 2) 证书(上传物 deploy/certs/{fullchain,privkey}.pem)
if [ -f "$REL/deploy/certs/fullchain.pem" ]; then
  install -m 644 "$REL/deploy/certs/fullchain.pem" "$ETC/certs/fullchain.pem"
  install -m 600 "$REL/deploy/certs/privkey.pem" "$ETC/certs/privkey.pem"
  log "certs installed"
else
  log "WARN: no cert files in $REL/deploy/certs (skip)"
fi

# 3) 环境文件(只在不存在时生成;含密钥 0600)
if [ ! -f "$ETC/imds.env" ]; then
  SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))")
  cat > "$ETC/imds.env" <<EOF
APP_ENV=production
DATA_DIR=$SRV/data
SESSION_SECRET=$SECRET
UAP_ISSUER=https://uap.meta-qa.cn
UAP_CLIENT_ID=
UAP_AUDIENCE=
UAP_REDIRECT_URI=https://imds.ksdch.cn/api/auth/uap/callback
UAP_SCOPE=openid profile
EOF
  chown root:imds "$ETC/imds.env" && chmod 640 "$ETC/imds.env"
  log "imds.env generated (fill UAP_CLIENT_ID/AUDIENCE after provisioning)"
fi

# 4) 代码同步
rsync -a --delete "$REL/backend/" "$SRV/backend/" --exclude data --exclude .venv
chown -R imds:imds "$SRV"
rsync -a --delete "$REL/frontend/dist/" "$WWW/"
chown -R nginx:nginx "$WWW"
log "code synced"

# 5) venv(离线 wheel 安装:服务器直连 PyPI CDN 仅 ~20-60KB/s,2026-11-28 实测;
#    wheel 由工作站按 linux/cp314 预下载,随包上传到 $REL/wheels)
#    解释器:复用 uv 托管 CPython 3.14.8(与 cs 项目同版),从 /srv/cs/python 复制到
#    /srv/imds/python —— ProtectHome=true 下服务用户不能执行 /root 下的解释器
PYROOT=$SRV/python
if ! ls "$PYROOT"/cpython-3.14*/bin/python3.14 >/dev/null 2>&1; then
  rm -rf "$PYROOT"/cpython-3.14*
  cp -a /srv/cs/python/cpython-3.14.8-linux-x86_64-gnu "$PYROOT"/
  cp -a /srv/cs/python/cpython-3.14-linux-x86_64-gnu "$PYROOT"/ 2>/dev/null || true
  log "interpreter copied to $PYROOT"
fi
PYBIN=$(ls "$PYROOT"/cpython-3.14.8*/bin/python3.14 | head -1)
cd "$SRV/backend"
rm -rf .venv
"$PYBIN" -m venv .venv
[ -x .venv/bin/pip ] || .venv/bin/python -m ensurepip -q --upgrade
.venv/bin/pip install -q --no-index --find-links "$REL/wheels" \
  -r "$REL/backend/imds-requirements-clean.txt"
chown -R imds:imds "$SRV"
log "venv built offline ($( .venv/bin/python --version 2>&1 ))"

# 6) 建表(无 alembic;create_all 幂等)
sudo -u imds env DATABASE_URL="sqlite:////srv/imds/data/imds.sqlite3" DATA_DIR=$SRV/data \
  .venv/bin/python -c "import app.models; from app.core.db import Base, engine; Base.metadata.create_all(engine); print('tables ready')"

# 7) systemd + nginx
install -m 644 "$REL/deploy/systemd/imds.service" /etc/systemd/system/imds.service
systemctl daemon-reload
systemctl enable --now imds
install -m 644 "$REL/deploy/nginx/sub-imds.conf" /etc/nginx/conf.d/sub-imds.conf
nginx -t
systemctl reload nginx
log "systemd+nginx applied"

sleep 2
systemctl --no-pager --lines=5 status imds || true
curl -s --max-time 5 "http://127.0.0.1:$PORT/api/health" || true
echo
log "install done"
