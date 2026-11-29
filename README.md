# IMDS 线束报告自动化

面向 KSD 线束项目：把 `416-2 BSMV.xlsx` 的 BOM，自动填进 **IMDS 官网**（Oracle ADF 老系统）的 MDS 树里。
同时附一个自建的记录站点 `imds-portal/`（已上线 https://imds.ksdch.cn），用于跟踪模块状态、零件挂载进度与收发件箱流水。

官网没有 API，全流程走浏览器自动化（Playwright over CDP），接管用户自己启动的 Chrome。
**登录（含 MFA 一次性代码）永远由人手动完成，脚本不碰。**

---

## 两条自动化流程

| 流程 | 脚本 | 什么时候用 |
|---|---|---|
| **建模块** | `docs/官网探索归档/mod_create.py` | 新模块号在官网还不存在时：查不到 → 建工作副本 → 填名称/零件号 → 保存 |
| **加零件** | `docs/官网探索归档/run_guarded.py`（单件）+ `batch_558.py`（按 BOM 批量） | 模块已存在（工作副本 0.01）时，逐件挂零件并保存 |

---

## 前置：启动可接管的浏览器

1. 双击桌面 **`IMDS调试浏览器.bat`**
   （本质是 `chrome.exe --user-data-dir=<项目>\.browser-profile --remote-debugging-port=9222 https://www.mdsystem.com/imdsnt/`）
2. 在打开的窗口里手动登录（用户ID → 密码 → 一次性代码）
3. 脚本通过 `connect_over_cdp("http://localhost:9222")` 接管这个窗口

> 这个 Chrome 进程是**你**启动的，任务中断不会带走它；脚本自己拉起的浏览器会随任务结束被杀。
> 登录态存在 `.browser-profile/`（已 gitignore），别删、别复制、别在同一 profile 上开第二个实例。

依赖：Python 3.10+、`playwright`、`openpyxl`。

---

## 用法

### 建模块

```bash
cd docs/官网探索归档

# 只做存在性检查（必须查到「无数据」才允许建）
python mod_create.py --part 30G971558AB --check-only

# 完整创建：查不到 → Alt+Shift+1 开工作副本 → 填名称+零件号 → 保存 → 回查找页复核
python mod_create.py --part 30G971558AB --name LTGS.TUERSTEUERGER
```

### 加零件（单件）

```bash
python run_guarded.py --part N0370935 --imds 560990131/1 --len 2.415 --ds 1542316314
```

| 参数 | 含义 |
|---|---|
| `--part` | 零件号（BOM 第 3 列） |
| `--imds` | 供应商 MDS 号 + 版本，`主号/版本`（BOM 第 11 列，`/` 前为主号） |
| `--len` | 导线用量（米）；非导线件由批量脚本按数量传 |
| `--density` | 线密度 g/m 兜底值（默认 4.3，实际以服务器回读为准） |
| `--ds` | 数据表号；页面掉错误页时用来重开视图 |
| `--skip-create` | 树里已有该节点时跳过建节点 |
| `--dry` | 只走到填表前，不提交保存 |

### 加零件（按 BOM 批量）

```bash
python batch_558.py 30G971558AB          # 导线批：对账后跑待跑件
python batch_558.py 30G971558AB --dry
python batch_qty.py 30G971558AB          # 论个件批（端子/连接器/卡钉/扎带）
python batch_qty.py 30G971558AB --check  # 只做三方对账，不跑件
```

**断点接续与数据检查（2026-11-29 加）**：
- 每件成功 → 本地台账（`_wire_done.json` / `_qty_done.json`）+ Portal `PATCH added_flag` 双写；
  中断后直接重跑脚本即自动接续。
- 启动自动三方对账：Portal `added_flag` × 本地台账 × 官网树只读快照
  （`run_guarded.py --check-tree`，纯只读不点按钮，落 `_tree_state.json`）。
- 对账处置：两边已完成/树里已挂 → 跳过；台账有 Portal 没有 → 自动补回写；
  数量 0 半成品行（`0ˣ…`）→ 标出跳过，等人工补数量或删除；
  树脏/确认弹窗残留/错误页 → 告警提示先处理现场。
- 数据源默认 Portal API（清洗后字段），Portal 不可达自动回退 BOM Excel。

### 跑完终检

```bash
python _verify_all.py        # 逐节点核对名称/零件号/数量/重量，落 _verify.json
python dump_ui.py            # 界面现场快照（PAGE/LAYERS/ELEMENTS/TREE），排查用
```

---

## 硬规则（违反会丢登录态或污染数据）

1. **禁止 `goto` 改 URL**。直接跳 `faces/*` 地址会触发 ADF 会话保护，踢回登录页；一切导航只走页面菜单/按钮。
2. **禁止清 cookie / localStorage**，禁止在同一 profile 上再开第二个浏览器实例。
3. **MFA 一次性代码必须人工输入**，不要尝试自动化。
4. **生产环境（含云端 Portal）只读探查期间不点提交/保存/删除/转发**，除非用户当次明确确认。
5. **点行前必须确认详情面板已切到该节点**（ADF 客户端选中 ≠ 服务端 currentRow），否则字段会写到上一个节点上。
6. 保存后一律**以服务端回读为准**（S10 复核），不信 DOM 里的中间态。

---

## 目录

```
├─ docs/
│  ├─ README.md                     项目地图（agent 导航用）
│  ├─ 踩坑与设计决策.md              ⭐ 所有踩过的坑 + 为什么这样设计
│  ├─ IMDS手册15.4精读笔记.md       官方手册精读（业务规则底座）
│  ├─ 页面结构笔记.md               官网 DOM/选择器/iframe 结构
│  ├─ IMDS记录网站-设计文档-v1.md    imds-portal 设计
│  └─ 官网探索归档/
│     ├─ 页面指纹表.md              ⭐ 页面识别 + 工具栏稳定 ID + 等待策略
│     ├─ run_guarded.py             ★ 加零件主脚本（守卫式 11 步）
│     ├─ mod_create.py              ★ 建模块主脚本
│     ├─ batch_558.py               按 BOM 批量跑
│     ├─ dump_ui.py / _verify_all.py  现场快照 / 终检
│     └─ _probe_*.py                探路用一次性脚本（保留作证据）
├─ 参考数据/                        BOM、状态跟踪表、Excel 结构分析（账号密码不入库）
├─ imds-portal/                     记录站点（FastAPI + Vue3），部署见 deploy/README.md
└─ .browser-profile/                调试浏览器 profile（含登录态，gitignore）
```

## 性能基线

单件导线从空节点到保存复核：**约 28.5s**（历史 41.6s → 32.1 → 28.5，靠三件事：修网络等待判据、改 DOM 静止判据、粘贴替代逐字输入）。
整模块 7 件 211s。优化过程与踩坑见 `docs/踩坑与设计决策.md`。
