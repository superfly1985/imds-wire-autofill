# 部署手册(imds.ksdch.cn)

> 遵循 `54.MetaPortal/docs/PROJECT_DEPLOYMENT_STANDARD.md`。

## 资源登记(2026-11-28 首次部署)

| 项 | 值 |
|---|---|
| 项目 id | `imds` |
| 域名 | `imds.ksdch.cn`(DNSPod A 记录 → 49.232.199.131,RecordId 2463455933) |
| Web 根 | `/var/www/imds` |
| 暂存目录 | `/root/imds` |
| Nginx | `/etc/nginx/conf.d/sub-imds.conf`(本仓库 `deploy/nginx/sub-imds.conf`) |
| 环回端口 | `9223`(上线前 `ss -ltnp` 复核;2026-11-28 实测空闲后占用) |
| systemd | `imds.service` |
| 数据目录 | `/srv/imds/data`(owner `imds:imds`,SQLite WAL) |
| 运行用户 | `imds`(`useradd -r -s /sbin/nologin imds`) |
| 环境 | `/etc/imds/imds.env`(640 root:imds,`deploy/imds.env.example` 生成) |
| 证书 | `/etc/imds/certs/`(腾讯 DV DNS_AUTO,id `cjCxaQTa`,2026-11-28 首签) |
| UAP | 项目 `imds` + browser 客户端 `imds-web`(PKCE 无 secret,`deploy/uap/provision_imds.py`;回调含生产 + dev 5174) |
| 解释器 | `/srv/imds/python/cpython-3.14.8-linux-x86_64-gnu`(从 /srv/cs/python 复制,ProtectHome 要求) |
| 云防火墙 | **不新增任何规则**(80/443 已开) |

## 首次部署实录(2026-11-28)与坑

- **服务器直连 PyPI CDN 仅 ~20-60KB/s**,`uv sync --frozen` 锁定 pypi.org 源,UV_DEFAULT_INDEX 换清华镜像**不生效**(lock 内记录 registry URL)。正解:工作站 `uv export --frozen` 出 requirements → `pip download --platform manylinux* --python-version 3.14 --only-binary=:all:` 预下 wheel(16MB)→ scp 上传 → `pip install --no-index --find-links` 离线装。
- **pip download 在 Windows 上会漏 linux-only 包**(环境 marker 按 Windows 求值):uvloop(`sys_platform != 'win32'`)被过滤,服务器装包时报缺。补:`pip download uvloop==0.23.0 --platform ... 单独拉`。
- **解释器复用**:uv 托管 CPython 3.14.8 与 cs 同版,直接 `cp -a /srv/cs/python/cpython-3.14.8* /srv/imds/python/`,不重新下载;ProtectHome=true 下服务用户不可执行 /root 下的解释器。
- **pkill 自杀坑**:`pkill -f 'install_imds.sh'` 若与后续命令同一条 ssh 行,命令行自身含该串会被匹配自杀。用 `[i]` 字符类正则(`install_[i]mds.sh`)且 pkill 与重启拆成两条 ssh。
- imds-requirements-clean.txt 是从 uv.lock `uv export --frozen --no-dev --no-hashes` 生成后删 `-e .` 行。

## 发布流程(每次上线)

1. 本地:`backend` `uv sync && uv run pytest`;`frontend` `npm run build`
2. 打包:`tar -czf imds-release.tgz --exclude='backend/.venv' --exclude='backend/data' --exclude='__pycache__' --exclude='.pytest_cache' --exclude='.ruff_cache' --exclude='frontend/node_modules' --exclude='deploy/certificates/.tmp' backend frontend/dist deploy`
3. `scp -P 59015 -i ~/.ssh/sk001.pem -o IdentitiesOnly=yes imds-release.tgz root@49.232.199.131:/root/`
4. 服务器(依赖已就位,常规发布无需重建 venv):
   ```bash
   cd /root/imds && rm -rf frontend backend deploy && tar -xzf /root/imds-release.tgz -C /root/imds
   rsync -a --delete /root/imds/frontend/dist/ /var/www/imds/ && chown -R nginx:nginx /var/www/imds
   rsync -a /root/imds/backend/ /srv/imds/backend/ --exclude data --exclude .venv && chown -R imds:imds /srv/imds
   systemctl restart imds && systemctl status imds
   curl -s https://imds.ksdch.cn/api/system/health
   ```
   (依赖变更时:本地重新 export+download wheels 上传,再跑 `bash deploy/install_imds.sh`)
5. 回滚:`/srv/imds/backups/<时间戳>/` 反向 rsync + restart(install 脚本备份逻辑沿用 cs 模式;当前版本首次部署无历史)。

## 注意

- 禁 Docker;uvicorn 只绑 127.0.0.1。
- `/etc/imds/imds.env` 含 SESSION_SECRET 与 MAIL_SECRET(邮件授权码 Fernet 密钥,`Fernet.generate_key()` 生成),640,永不入仓库。
- SQLite 即 `/srv/imds/data/imds.sqlite3`;发布前快照。
- 生产无 create_all;表结构变更走 alembic(M2 引入)或离线 create_all 幂等补表。
- **离线补表坑(2026-11-29)**:在服务器跑 create_all 必须 `set -a && . /etc/imds/imds.env && set +a` 先加载 env——否则 Settings 落到默认 `backend/data/`,建表建到错误路径(服务读的是 `/srv/imds/data/`)。另外 env 文件是 systemd 格式,`UAP_SCOPE=openid profile` 值含空格,bash source 时会报一条 `profile: command not found`,无害可忽略。

## 机器接入 API(2026-11-29 上线)

- 新增 `app/api/machine.py`(前缀 `/api/machine`,全部走 `X-API-Key` 头)：
  `GET /modules`(模糊查模块) / `GET /modules/{no}`(模块+进度) /
  `GET /modules/{no}/parts`(清洗后零件清单) / `PATCH /parts/{id}`(回写 added_flag/version)。
- 用途：官网自动化脚本的数据源从 Excel 换成云端 —— 零件号/IMDS 号在导入管道已清洗
  (`part_no=N10707401`、`imds_main=1430705332`),脚本不再自己读原始 Excel 的脏值
  (`N 107 074 01 `、`73308220 / 107`),20:39 实测脏零件号把树里的节点名都带脏了。
- 测试:`tests/test_machine.py`(门禁 401 / 字段清洗 / 回写标记)。

## 邮件管理(2026-11-29 上线)

- 移植自 70.Config_Search_Ref:`mail_client/mail_crypto/mail_store/mail_render/mail_worker` + `api/mail.py` + `models/mail.py`(mail_config/mail_state/mail_history 三表)。
- **核心差异**:附件解析从 CS 的 htm 订单/配置改为 **Excel 特征识别**(文件名含 imds/bsmv/跟踪表/camds)→ `run_import(source="email")` 与网页导入按钮共用同一管道;zip 内 Excel 逐个处理(zip 炸弹防护保留);非 Excel 附件 ignored。
- worker 常驻线程在 lifespan 启动(enabled=false 空转);生产 MAIL_SECRET 已入 env,缺它时邮件功能报 400 但站点照常起。
- 真实邮箱联调:管理员在"邮件管理"页配置 IMAP/SMTP/授权码/白名单 → 测试 IMAP 连接 → 启用轮询。
