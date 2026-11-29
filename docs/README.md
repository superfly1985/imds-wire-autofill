# 项目地图（AGENT 导航用）

> 更新：2026-11-29。目的：让任何 agent 第一次进项目就找对路径，不翻旧记忆里的失效路径。

## 目录结构与用途

```
03.IMDS自动填写/
├─ imds-portal/            ★ 正式项目：IMDS 记录网站（FastAPI+Vue3，已上线 https://imds.ksdch.cn）
│   ├─ backend/            后端（.venv 是本地开发环境,勿动）
│   ├─ frontend/           前端（node_modules/dist 为构建产物,勿动）
│   ├─ deploy/             部署手册/脚本（发布流程看 deploy/README.md）
│   └─ README.md
├─ 参考数据/               ★ 核心业务资料
│   ├─ 416-2 BSMV.xlsx     模块主数据/BOM/端子线径（导入管道的输入样板）
│   ├─ IMDS状态跟踪表.xlsx  四项目流水（FAW/PPE/VOLVO/CAMDS）
│   ├─ Excel结构分析.md    表结构逐列分析(已消化进 backend/app/services/importer.py)
│   └─ 账号密码.txt        敏感!勿提交 git、勿外传
├─ docs/                  全部文档
│   ├─ IMDS记录网站-设计文档-v1.md   平台设计(清洗规则 4.2 八规则在此)
│   ├─ IMDS手册15.4精读笔记.md      ⭐ IMDS 官方手册精读(业务规则底座,自动填写必读)
│   ├─ 页面结构笔记.md              ⭐ IMDS 官网(老系统)页面结构+选择器(官网自动化查询回填必读)
│   ├─ 官网探索归档/                探索期原始产物 + 实测脚本
│   │   ├─ 页面指纹表.md            ⭐⭐ 页面识别底座:URL+选中Tab 双层识别、工具栏稳定ID、等待策略(自动化动手前必读)
│   │   ├─ imds_probe.py            页面指纹探测器(纯只读,输出结构化 JSON)
│   │   └─ 截图/  页面快照/  探索脚本/  运行结果/
├─ .browser-profile/       IMDS 调试浏览器 Chrome 配置(桌面 IMDS调试浏览器.bat 硬编码此路径!)
├─ .playwright-cli/        playwright-cli 工作缓存(可随时清空)
└─ .workbuddy/             WorkBuddy 工作区数据(自动生成,含 memory/,勿删)
```

## 已删除/已迁移（旧路径失效,勿找）

- `00.宸ュ叿杞欢/03.IMDS鑷姩濉啓/`（乱码目录）：其中 .browser-profile（含 IMDS 登录态）已于 2026-11-29 迁移到本项目根 `.browser-profile/`，目录已删除。
- 顶层曾有的 `截图/ 页面快照/ 探索脚本/ 运行结果/ 页面结构笔记.md IMDS手册15.4精读笔记.md`：已移入 `docs/` 与 `docs/官网探索归档/`。
- imds-portal 下历史部署 tar 包（wheels/fix-status/imds-m2 等 .tgz）：已清理。

## 两份关键知识的定位

| 想做什么 | 读哪份 |
|---|---|
| 官网自动化查询回填（IMDS 状态/日期回填 source=website） | `docs/页面结构笔记.md` + 归档里的探索脚本（CDP attach 模式可复用） |
| 自动填写/提交前预检（未来功能） | `docs/IMDS手册15.4精读笔记.md` 第 10/23 节（检查规则、硬规则对照） |
| 理解 Excel 导入管道 | `参考数据/Excel结构分析.md` + `imds-portal/backend/app/services/importer.py` |
| 部署/发布 imds-portal | `imds-portal/deploy/README.md` |

## 硬规则（继承自项目记忆,勿违反）

- 绝不执行可能导致 IMDS 官网登录失效的操作：禁止 goto 改 URL、禁止清 cookie、禁止重复开同 profile 的第二个浏览器实例。
- 生产环境（云端 imds.ksdch.cn）只读探查绝不点提交/保存/删除按钮，除非用户明确确认当次操作。
- MFA 一次性代码必须用户手动输入。
