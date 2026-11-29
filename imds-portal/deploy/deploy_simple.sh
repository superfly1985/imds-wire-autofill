#!/usr/bin/env bash
set -euo pipefail
cd /root/imds
rm -rf frontend backend
tar -xzf fe-parts.tgz -C .
rm fe-parts.tgz
rsync -a --delete frontend/dist/ /var/www/imds/ && chown -R nginx:nginx /var/www/imds
rsync -a /root/imds/backend/ /srv/imds/backend/ --exclude data --exclude .venv
chown -R imds:imds /srv/imds
systemctl restart imds
sleep 2
curl -s http://127.0.0.1:9223/api/system/health; echo
