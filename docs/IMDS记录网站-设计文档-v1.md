# IMDS 记录网站 — 设计文档

> 版本 v1 送审稿 · 2026-11-28
> 目标：独立于 IMDS 官网的**结构化数据记录/跟踪/清洗平台**，为后续 IMDS 自动化 Skill 提供数据源（API 读取），替代直接读 Excel。
> 前端设计语言与工程规范继承 `D:\01.AwesomeProject\70.Config_Search_Ref`（已验证的同形态先例）。
> 基础数据事实依据：《参考数据/Excel结构分析.md》（416-2 BSMV.xlsx + IMDS状态跟踪表.xlsx 实测画像）。

---

## 一、目标与边界

### 1.1 要解决的问题

| 现状痛点 | 本系统方案 |
|---|---|
| 数据散在多个 Excel（BSMV 主数据 + 跟踪表流水），靠人肉对齐 | 结构化入库，模块号规范化后自动关联 |
| 日期/IMDS号/状态枚举三种写法混乱，每次用都要现清洗 | 导入时一次性清洗落库，保留原始值可追溯 |
| 自动化 Skill 直接读 Excel：脆、慢、无状态 | REST API 直读：待挂零件清单、模块状态一键获取 |
| 挂件进度（20 个零件加到第几个）无跟踪 | 模块零件完成度实时可见，自动化可回写进度 |
| 无导入历史 | import_batches 全程留痕 |

### 1.2 边界（本期不做）

- 不做 IMDS 官网操作的替代/回放（官网自动化仍走 playwright 脚本，本系统只管数据）
- 不做胶带/导线按重量引用的特有业务流建模（官网流程问题，与本系统无关；重量数值照存）
- 不做多租户；单团队使用
- 手机客户端后置（同参考项目决策）

---

## 二、基础决策（继承参考项目，已验证）

| 决策项 | 选择 | 理由 |
|---|---|---|
| 前端 | Vue 3 + TypeScript + Vite + **Naive UI** + Pinia + vue-i18n | 与参考项目完全同栈，组件/布局/主题代码可直接借用 |
| 后端 | FastAPI + SQLAlchemy + Alembic，uvicorn | 同栈；团队 Python 背景 |
| 数据库 | SQLite + WAL | 单机单团队，最大表（FAW流水）1233 行，量级无忧 |
| 布局 | 左侧边栏(深墨蓝渐变) + 顶栏，内容区 `#e9edf2`、卡片暖白、工业蓝 `#2080f0` 主色 | 直接复用参考项目定稿的设计规范（含高密度表格/统计条/工具栏三段式） |
| 认证 | 本地账号密码登录 + **API Key**（给 Skill 用） | 不接 UAP（独立工具站），API Key 满足 Skill 无头读取 |
| 部署 | 腾讯云 49.232.199.131，Nginx + systemd，遵循 54.MetaPortal 治理标准 | 已有先例；域名待定（建议 `imds.meta-qa.cn`） |
| 数据起点 | 全新不迁：两个 Excel 经导入模块首次入库，原始 Excel 归档留存 | 数据量小，清洗落库即迁移 |

---

## 三、数据模型设计

### 3.1 设计原则（同参考项目）

1. 全部 snake_case；每表 `id` 主键 + `created_at/updated_at`
2. **原始值不丢**：清洗列与原始列并存（`date_submitted_raw` + `date_submitted`）
3. 索引只按真实查询路径建
4. 每次导入留痕（import_batches）
5. **数据权威性（用户明确声明）**：**官网获取的数据永远比导入的数据权威**。提交日期 / 审批日期 / 状态等字段是后续「查询回填」功能的输入——自动化从官网读到的值回写后即为权威值，再次导入 Excel **不得覆盖**已存在的官网回填值。实现：官网回写字段带 `source` 标记（import / website），回写优先级 website > import。

### 3.2 表清单

| 表 | 说明 |
|---|---|
| **projects** | 项目域（FAW-IMDS / PPE-IMDS / VOLVO-IMDS / CAMDS…），来源 sheet 名 |
| **modules** | 模块主表（核心）。主键=`module_no_norm`（规范化大众模块号） |
| **bom_parts** | BOM 零件明细，属模块。业务键=(module_no_norm, part_no, ident) |
| **imds_flows** | IMDS 提交/审批流水。业务键=(module_no_norm, imds_main, imds_version) |
| **status_dict** | 状态枚举映射（原始值→标准值），清洗与展示共用 |
| **org_codes** | 提交code / 邓白氏码 / 供应商编号 字典 |
| **cleaning_rules** | 清洗规则配置（可调，不硬编码） |
| **import_batches** | 导入批次（文件名、行数、成功/警告/失败计数、时间） |
| **users / api_keys** | 登录账号 + Skill 用的 API Key |
| **module_progress** | 挂件进度跟踪（自动化回写）：模块内零件完成数/总数、最近操作、状态机（未开始/进行中/待检查/已提交/已接受/被拒） |

### 3.3 核心表详设

#### modules（模块主表）

| 列 | 类型 | 说明 |
|---|---|---|
| module_no_norm | TEXT PK | 规范化模块号（去`_`/空格、大写），如 `30G971558AB` |
| module_no_raw | TEXT | 首次见到的原始写法（如 `30G_971_558_AB`） |
| project_id | FK | 所属项目域 |
| name_de | TEXT | 德文名（LTGS.TUERSTEUERGER） |
| name_cn | TEXT | 中文名（线束-门护板） |
| drawing_no | TEXT | 图纸号（TAB016427FK） |
| drawing_date | DATE | 图纸日期（解析后） |
| weight_g | REAL | 认可重量（数值化，克） |
| vehicle_type | TEXT | 车型（IR/AUT/E6L-AUT…，大小写规范化） |
| aem_frozen | TEXT | 冻结AEM |
| remark | TEXT | 备注 |

#### bom_parts（BOM 零件明细）

| 列 | 类型 | 说明 |
|---|---|---|
| id | PK | |
| module_no_norm | FK→modules | |
| part_no | TEXT | 图纸散件零件号（trim 后） |
| ident | INTEGER | 切片内部编号（零件正确性校验键） |
| part_type | TEXT | 散件名称（连接器/端子/导线/胶带/卡钉/扎带） |
| **ref_type** | TEXT | **引用方式：quantity（按数量）/ weight（按重量）** —— 由 part_type 规则推导：胶带/导线→weight，其余→quantity |
| qty | REAL | 系统用量（数值化；weight 型时单位为克） |
| wire_gauge | REAL NULL | 端子线径（非端子件为 NULL=业务性缺失） |
| ckd_lc | TEXT | CKD / LC |
| supplier | TEXT | 供应商（规范化） |
| bmg | TEXT | BMG（品牌#编号） |
| imds_ref_main | TEXT | 散件 IMDS 主号（引用时按此搜索） |
| imds_ref_ver | TEXT NULL | BOM 记录的版本号（**仅参考，不参与搜索**——实测版本会过时，如 /3→/7） |
| elv_no | TEXT | FAW-VW ELV Number |
| report_date | DATE | 报告时间 |
| main_material | TEXT | 主要材料 |
| test_org | TEXT | 送检机构（SGS/CTI） |
| **added_flag** | BOOLEAN | 官网挂件完成标记（自动化回写） |
| **added_version** | TEXT NULL | 官网实际引用的版本（如 /7，与 BOM 记录可能不同） |

#### imds_flows（IMDS 流水）

| 列 | 类型 | 说明 |
|---|---|---|
| id | PK | |
| module_no_norm | FK | |
| imds_main | TEXT | IMDS 主号（规范化，无空格） |
| imds_version | TEXT | 版本（取流水行里的，无则 NULL） |
| project_phase | TEXT | 项目/阶段编码（BSUV PA IR…） |
| weight_submitted_g | REAL NULL | 提交重量（数值化） |
| weight_approved_g | REAL NULL | 认可重量 |
| date_submitted | DATE NULL | 提交日期 |
| date_approved | DATE NULL | 审批日期 |
| status_std | TEXT | 标准状态（processing / accepted / rejected / unbrowsed / browsed / cancelled，经 status_dict 映射） |
| status_raw | TEXT | 原始状态串 |
| submit_code | TEXT | 提交code（全角半角规范化） |
| duns | TEXT | 邓白氏码 |
| aptiv_no | TEXT NULL | 安波福号（仅 9 行有值） |
| aptiv_pn | TEXT NULL | Aptiv PN（仅 PPE 域） |
| remark | TEXT | 备注 |
| is_latest | BOOLEAN | 同主号最新版本标记（查询加速） |
| **source** | TEXT | 数据来源：`import`（Excel导入）/ `website`（官网回填）。**website > import 权威**；导入合并时已有 website 值的字段不被覆盖 |

#### status_dict（状态映射）

| raw_value | std_value |
|---|---|
| 正在被处理 | processing |
| 还未被浏览 | unbrowsed |
| 已被浏览的 | browsed |
| 已被接受的 | accepted |
| 已经被拒绝 | rejected |
| 已被拒绝的 | rejected |
| 取消…/cancelled by sender | cancelled |

### 3.4 关联模型（实测验证）

- `modules.module_no_norm` ↔ `imds_flows.module_no_norm`：跨文件唯一可靠关联键
- BOM 散件级 IMDS 与流水模块级 IMDS **粒度不同，不强行关联**，分表存放
- 同模块多版本流水：`is_latest` 标记 + 版本号解析

---

## 四、数据上传与清洗管道

### 4.1 上传流程（前端 `/import` 页）

```
选文件(或拖拽) → 选择目标(sheets自动识别) → 解析预览(前50行+统计)
→ 清洗预览(每列: 原始值→清洗值 对照, 警告行高亮) → 确认导入 → import_batches 留痕
```

支持：416-2 BSMV.xlsx 型（多 sheet 主数据）、IMDS状态跟踪表.xlsx 型（多项目域流水）。sheet→表映射规则可配置。

### 4.2 清洗规则（cleaning_rules 表驱动，顺序执行）

| # | 规则 | 逻辑 | 依据 |
|---|---|---|---|
| 1 | 模块号规范化 | 去`_`/空格、大写 | BOM 与跟踪表两套写法，规范化后 10/10 全匹配 |
| 2 | 零件号规范化 | 去空格/`_`（如 `N 105 116 01 `→`N10511601`） | 尾随/内部空格大量存在 |
| 3 | IMDS号规范化 | 去空格、按`/`拆分：**前面=IMDS主号，后面=版本**；纯数字→版本 NULL；**版本 `0.01`=编辑中未提交状态** | `73308220 / 107`、`1430705332/ 1` 等四种脏形态 |
| 4 | 日期解析 | 依次尝试 `dd.mm.yyyy` / `yyyy.mm.dd` / `yyyy.m.d`；>今天 → 警告不阻断 | 三种格式混用 + PPE 有 2028 占位日期 |
| 5 | 状态映射 | status_dict 查表，未命中→新增候选行待确认 | 已被拒绝的/已经被拒绝 并存 |
| 6 | 重量数值化 | 剥`g`/`(g)`前缀缀；双值`6356g/6331g`→取首值+原值入 raw；`N/A`→NULL | |
| 7 | ref_type 推导 | part_type∈{导线,胶带}→weight，其余→quantity | 重量引用流程 |
| 8 | 提交code拆分 | **数字部分=编码，中文部分=名称**（如 `12345（某某公司）`→code=`12345`, org_name=`某某公司`）；全角括号→半角 | |

每条规则产出：`转换数 / 警告数 / 失败数`，预览页逐条展示。

### 4.3 质量警告分级

- **警告（不阻断）**：未来日期、IMDS 纯数字缺版本、状态未命中映射
- **错误（该行拒收，入 batch 报告）**：模块号为空、IMDS 主号为空且非材料行

---

## 五、API 设计（供 Skill / 自动化脚本消费）

认证：请求头 `X-API-Key`。前缀 `/api/v1`。

### 5.1 读取类（Skill 高频）

| 端点 | 说明 |
|---|---|
| `GET /modules?project=&status=` | 模块列表 + 最新 IMDS 状态 + 挂件进度摘要 |
| `GET /modules/{module_no_norm}` | 模块详情（含 BOM 统计、最新流水） |
| `GET /modules/{no}/bom` | **零件清单（含 added_flag），自动化挂件的直接输入** |
| `GET /modules/{no}/next-part` | **下一个待挂零件**（imds 主号 + 数量 + ref_type + ident），含正确性校验字段 |
| `GET /modules/{no}/flows` | 该模块全部流水（版本历史） |
| `GET /flows?status=rejected` | 跨模块状态检索 |
| `GET /stats/overview` | 首页统计：各项目域 模块数/已接受/被拒/未完成挂件数 |

### 5.2 回写类（自动化结果回写）

**权威性规则**：回写即官网权威值。提交日期 / 审批日期 / 状态三个字段是「查询回填」功能的核心输入——回写值落库后标记 `source=website`，后续 Excel 导入不覆盖。

| 端点 | 说明 |
|---|---|
| `POST /modules/{no}/parts/{ident}/added` | 标记挂件完成，body: `{actual_version, actual_imds_main}`（官网实际版本可能≠BOM） |
| `POST /modules/{no}/progress` | 更新进度状态机 |
| `POST /modules/{no}/flows` | 追加/回写流水（提交/审批后回写，含 status/date_submitted/date_approved，source=website） |

### 5.3 管理类

| 端点 | 说明 |
|---|---|
| `POST /upload` | 上传 Excel（multipart），返回批次号+清洗预览 |
| `POST /import/{batch_id}/confirm` | 确认入库 |
| `GET /batches` / `GET /batches/{id}` | 导入历史与明细 |
| `GET/PUT /cleaning-rules` | 清洗规则管理 |
| `GET/POST /status-dict` | 状态映射维护 |

### 5.4 Skill 使用示例（未来自动化脚本视角）

```
1. GET /modules/30G971558AB/next-part
   → {imds:'155491000', qty:3, ref_type:'quantity', ident:24346}
2. 官网执行挂件（现有 playwright 流程）
3. POST /modules/30G971558AB/parts/24346/added
   body: {actual_version:'/4'}
4. 循环直到 next-part 返回 404（全部完成）
```

---

## 六、前端页面设计

### 6.1 信息架构（侧边栏）

- **总览**：`/` 统计看板（各项目域状态卡片 + 待办挂件列表）
- **数据管理**
  - 模块台账 `/modules`（核心页）
  - BOM 零件 `/modules/:no/bom`（模块详情内嵌 Tab）
  - IMDS 流水 `/flows`
  - 字典管理 `/dicts`（状态/组织编码）
- **数据导入**：`/import`（上传→清洗预览→确认）
- **系统**：`/users`（账号+API Key）· `/settings`（清洗规则）

### 6.2 模块台账页（照参考项目数据页三段式）

- **统计条**：模块总数 / 已接受 / 被拒绝 / 未审批 / 挂件未完成数（彩色数字）
- **工具栏**：项目域筛选 · 状态筛选 · 搜索(模块号/名称/图纸号) · 右侧「+ 导入」「导出」
- **高密度表格**（size=small）：模块号 | 中文名 | 车型 | 图纸号 | 最新IMDS(主号/版本) | 状态(Tag彩色) | 提交日期 | 审批日期 | 挂件进度(8/20 mini进度条) | 备注
- 行点击 → 抽屉/路由进模块详情（Tab：基础信息 / BOM零件 / IMDS流水 / 官网挂件记录）

### 6.3 导入页三步向导

选文件 → **清洗预览**（左：原始/清洗对照表；右：规则命中统计+警告列表）→ 确认入库（批次号回显）

### 6.4 设计规范继承清单

深墨蓝渐变侧边栏(196/56折叠) · 工业蓝 `#2080f0` · 内容底 `#e9edf2` · 表头底色 `#eef3f8` · 13px/表格12px · 状态彩色 Tag（accepted=绿 rejected=红 processing=蓝 unbrowsed=灰）· 中英双语 vue-i18n · 固定每页行数分页

---

## 七、实施计划

| 阶段 | 内容 | 产出 |
|---|---|---|
| **M1 骨架** | 前后端脚手架（从参考项目裁剪）、登录+API Key、外壳布局 | 可登录的空壳站 |
| **M2 数据层** | Alembic 迁移（全部表）、清洗管道模块（纯函数+单测）、Excel 解析 | `POST /upload` 可用 |
| **M3 导入+台账** | 导入三步向导页、模块台账页、首两份 Excel 入库 | 数据可查 |
| **M4 API+进度** | 全部读端点 + 回写端点、挂件进度跟踪、状态机 | **Skill 可对接**（关键里程碑） |
| **M5 流水/统计** | IMDS 流水页、总览看板、字典管理 | 完整可用 |

依赖关系：M2 的清洗管道可先行独立开发测试（不依赖前端）；M4 是 Skill 接入门槛。

---

## 八、遗留问题 / 待拍板

1. **胶带 1430705332 在 IMDS 搜不到**——BOM 该行 IMDS 号疑似有误，入库时标记警告，待人工核实（数据质量类，不阻塞开发）
2. 部署域名（建议 `imds.meta-qa.cn`）需确认
3. 挂件进度状态机的状态集合需与官网实际流程最终对齐（当前：未开始/进行中/待检查/已提交/已接受/被拒）
4. CAMDS sheet 仅 1 行遗留数据——是否单独建 project 域，建议：建域但标记 inactive
