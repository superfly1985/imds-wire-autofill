# IMDS Portal — IMDS 记录管理网站

独立于 IMDS 官网的**结构化数据记录/跟踪/清洗平台**。为后续 IMDS 自动化 Skill 提供数据源（API 读取），替代直接读 Excel。

设计文档：`../docs/IMDS记录网站-设计文档-v1.md`

## 当前状态

- ✅ **数据结构已完成**（12 张表，见下）
- ✅ 后端骨架：登录（首位注册用户自动成为管理员）+ API Key 机器接入
- ⏸️ 前端页面：**待定**（页面清单未确定，暂不开发）
- ⏳ M2：清洗管道 + Excel 导入；M3：台账页；M4：Skill 对接 API

## 数据结构（12 表）

| 表 | 说明 |
|---|---|
| users / api_keys | 登录账号 / Skill 机器钥匙（`isk_` 前缀，X-API-Key 头） |
| projects | 项目域（FAW-IMDS / PPE-IMDS / VOLVO-IMDS / CAMDS，对应源 sheet） |
| **modules** | 模块主表。规范化模块号 `module_no_norm`（去`_`/空格、大写）= 全系统主关联键 |
| **bom_parts** | BOM 零件明细。业务键=(module, part_no, ident)；`ref_type`=quantity/weight（导线/胶带按重量引用）；`added_flag` 官网挂件回写 |
| terminal_specs | 端子线径 + IR/AUT 送检排序 |
| **imds_flows** | IMDS 提交/审批流水。业务键=(module, imds_main, version)；版本 `0.01`=编辑中未提交；**`source`=website 权威 > import，导入不覆盖官网回填值** |
| status_dict / org_codes | 状态枚举映射（已被拒绝的/已经被拒绝→rejected）/ 组织编码字典（提交code=数字编码+中文名称拆分） |
| cleaning_rules / import_batches | 清洗规则配置（表驱动）/ 导入批次留痕 |
| module_progress | 挂件进度状态机（未开始→进行中→待检查→已提交→已接受/被拒） |

## 启动（开发）

```bash
cd backend
uv sync --group dev                       # 安装依赖
uv run uvicorn app.main:app --port 9223   # 启动;开发环境自动建表
```

打开 http://127.0.0.1:9223/docs 查看 API 文档。首个注册用户自动成为管理员。

## 测试与 lint

```bash
uv run pytest tests/ -v
uv run ruff check app tests
```

## 环境变量（`.env` 放 imds-portal/ 根目录）

| 变量 | 说明 |
|---|---|
| `DATABASE_URL` | 留空 = `backend/data/imds.sqlite3` |
| `APP_ENV` | dev / production |
| `SESSION_SECRET` | 生产必须 ≥32 位随机串 |

## 目录

```
backend/
  app/
    core/     config.py(配置) db.py(SQLite+WAL)
    models/   12 张表的 ORM 定义(含设计文档字段注释)
    api/      auth.py(注册/登录/改密) apikeys.py(admin管理Key) system.py(健康检查/机器探测)
    services/ session.py(HMAC cookie) passwords.py(bcrypt) users.py apikeys.py
  tests/      test_models_smoke.py(建表+全链路+约束验证)
```
