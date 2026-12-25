<div align="center">

# Antigravity Codex Duo

**面向 Google Antigravity 的轻量级、零 MCP 插件：让你的 Antigravity 主控 Agent（Gemini、Claude 等）与 OpenAI Codex CLI 双向互补，具备双重防语言污染、只读反向挑错与零依赖本地实时看板。**

[![Tests](https://github.com/Sh1njuuovo/antigravity-codex-duo/actions/workflows/test.yml/badge.svg)](https://github.com/Sh1njuuovo/antigravity-codex-duo/actions/workflows/test.yml)
[![Platform](https://img.shields.io/badge/Antigravity-Plugin-4285F4?logo=google&logoColor=white)](https://github.com/Sh1njuuovo/antigravity-codex-duo)
[![Runtime](https://img.shields.io/badge/Codex_CLI-Native_Exec-10A37F?logo=openai&logoColor=white)](https://github.com/openai/codex)
[![OS](https://img.shields.io/badge/OS-macOS%20%7C%20Linux-lightgrey)](#前置条件)
[![Architecture](https://img.shields.io/badge/MCP-Zero_Overhead-orange)](#为什么选择-plugin-而非-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

[English](./README.md) | **简体中文**

</div>

---

<p align="center">
  <img src="./docs/assets/dashboard-timeline.png" alt="Antigravity Codex Duo 本地浅色工作台：本对话隔离、Token 缓存命中率与实时轨迹" width="100%" />
</p>

<details>
<summary>点击预览：深色主题 PR 风格代码 Diff 卡片 &amp; 5 字段结构化结果卡片</summary>
<br />
<p align="center">
  <img src="./docs/assets/dashboard-diff-dark.png" alt="Antigravity Codex Duo 深色主题双栏行号代码变更卡片" width="100%" />
</p>
<p align="center">
  <img src="./docs/assets/dashboard-output.png" alt="Antigravity Codex Duo 结构化最终输出卡片" width="100%" />
</p>
</details>

---

## 一句话安装（零折腾）

直接把下面这句话发给 **Antigravity**（App、IDE 或 `agy` CLI），无需额外依赖或 MCP 配置，全自动拉取并自检：

```text
请帮我把 https://github.com/Sh1njuuovo/antigravity-codex-duo.git 克隆到 ~/.gemini/config/plugins/antigravity-codex-duo，执行 chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh，然后运行一次 --mode setup 检查本机 Codex CLI 和当前默认模型配置。
```

*（更习惯命令行手动安装？见下方[快速开始](#快速开始)。）*

---

## 为什么做 Antigravity Codex Duo？

在日常工程协作中，**Antigravity 主控（Gemini / Claude 等）** 与 **OpenAI Codex CLI** 天然互补，但直接混用有明显痛点：

| 角色 | 核心优势 | 常见短板 |
| :--- | :--- | :--- |
| **Antigravity 主控（Gemini / Claude 等）** | 全局架构规划、复杂需求拆解、前端视觉对齐与审图、清晰的自然语言沟通、面向简洁实现的代码裁剪。 | 在底层 API 签名、具体字段名称或隐蔽边界条件上偶发事实性幻觉。 |
| **Codex CLI (GPT)** | 边界明确的多文件实现、复杂重构、本地迭代排错以及严谨的细节核查。 | 表达冗余、容易夹带多余异常捕获与兜底分支，或自作主张写外围检查脚本与长篇文档。 |

此外，多模型协作常被忽略的坑是 **上下文风格污染（In-Context Tone Contagion）**：如果把 Codex 的长篇原始输出直接塞回主对话，不仅疯狂吃上下文，还会让主控后续说话也染上生硬晦涩的味儿。

### 开箱即用的核心亮点

* **双重防语言污染**：编码模式默认用官方 `--output-schema`（`report.schema.json`）从源头把 Codex 最终回复锁死在 5 个结构化字段内；全量过程日志静默落盘 `~/.cache/antigravity-codex-duo/runs/`，再经独立轻量小窗口（`flash`）对照真实 `git diff` 脱水改写成大白话，主对话保持干净清爽。
* **双向互补与只读挑错**：思考把关、文档撰写、视觉对齐与微改动归主控；实质前后端编码、修 Bug、单测与重构归 Codex（`exec` / `resume`，可选 `--worktree`）；关键方案还能切 `-s read-only` 跑**证伪优先**的反向挑错与二轮 `recheck` 收敛。
* **原生 Antigravity 侧边栏面板 + 本地实时工作台（`127.0.0.1:8765`）**：纯 Python 3 标准库 + 轻量零依赖 Sidecar 转发（`sidecars/dashboard/`，**依然零 MCP**），既可直接在 Antigravity 侧边栏打开 `Codex Duo` 面板（自动锁定当前对话），也可在浏览器独立打开。支持 **`本对话` / `今天` / `全部`** 三档隔离、浅/深双主题切换、轻重分层时间线、带双栏行号与增删计数的独立文件 Diff 卡片、结构化结果卡片、可选聊天内联交付卡片（`<agent-embed>`）、一键「清理历史」与默认 7 天自动过期清理。
* **天然友好中转站与任意模型**：绝不写死模型（自动继承 `~/.codex/config.toml`）；不依赖官方 5h/7d 额度接口，直接按事件流实时汇总**本对话 / 今日 Token 消耗与 Prompt 缓存命中率**；对不兼容 Structured Outputs 的中转站也提供 `--no-schema` 一键关闭。

---

## 系统架构

```mermaid
flowchart LR
    User["用户"] <-->|"清晰简洁的交互"| Lead["Antigravity 主控<br/>总指挥 / 前端视觉 / 质检"]
    Lead -->|"1. 极简任务书 + 实现红线"| Exec["Codex CLI (exec / resume)<br/>workspace-write + --output-schema"]
    Lead -->|"2. 证伪优先事实核查"| Review["Codex CLI (review)<br/>沙箱: read-only"]
    Exec -->|"日志、diff 与命令摘要 -> ~/.cache"| Translator["独立翻译子窗口<br/>(轻量 Flash Subagent)"]
    Review -->|"日志与输出 -> ~/.cache"| Translator
    Translator -->|"平实事实摘要 + 冗余检查<br/>(以 git diff HEAD 为准)"| Lead
```

---

## 为什么选择 Plugin 而非 MCP？

本项目不引入多工具 MCP 状态机和本地数据库，而是直接复用 Antigravity 原生按需加载 Skill + 13 行常驻规则调用官方 `codex exec`：

| 对比维度 | Antigravity Plugin（Rule + Skill + `codex exec`） | 常见第三方 Codex MCP 封装 |
| :--- | :--- | :--- |
| **Token 开销** | 极低（常驻约 13 行规则，完整手册按需加载，派单一步到位）。 | 多工具 Schema 与多段路由流程常驻上下文，每轮额外消耗 Token。 |
| **运维复杂度** | 零第三方依赖、零 MCP 桥接服务，直接调用官方 `codex`。 | 需维护独立的 Node/Python MCP 桥接与本地状态库。 |
| **防污染隔离** | `--output-schema` 源头收口 + 落盘 `~/.cache/antigravity-codex-duo/runs/` + 独立小窗口过滤。 | 工具返回值通常直接注入主对话上下文。 |
| **原生能力复用** | 直接使用官方 `exec`、`resume <SESSION_ID>`、`--output-schema`、`--approve-for-me`、`--worktree` 与只读沙箱。 | 受限于第三方封装层的更新进度与宿主 API 变动。 |

---

## 任务路由与模型/档位自动定向

用户随时可在对话中直接点名任意模型和推理强度；未指定时，主控按以下 4 级复杂度自动推荐（不写死版本号，动态匹配本机最新配置）：

| 任务分级 | 典型场景 | 推荐模型角色 | 推荐推理强度 | 执行模式 |
| :--- | :--- | :--- | :--- | :--- |
| **L0：主控直办** | 论文/大仓库理解、架构设计、文档撰写、前端视觉对齐与高清审图、几行以内微改动 | **Antigravity 主控直接完成**（避开冷启动开销） | — | 直接完成 |
| **L1：轻量干活 / 复查收敛** | 局部修 Bug、补单测、单文件实质性逻辑改动、二轮 `recheck` 复查 | 速度型模型（如 `sol` 系列）或 `config.toml` 默认模型 | `low` / `medium` | `--mode exec` / `review` |
| **L2：标准开发 / 首轮审阅** | 前后端功能开发（前端先对齐视觉）、多文件常规重构、首轮只读幻觉审阅 | `config.toml` 当前主力模型 | `medium` / `high` | `--mode exec` / `review` |
| **L3：高难攻坚 / 大型重构** | 大型多模块重构、复杂算法与并发排错、高风险设计证伪审阅 | 本机最新旗舰模型 | `high` / `xhigh`（极难且确认后可用 `max`） | `--mode exec`（`--worktree`）/ `review` |

---

## 实测案例与量化对比

以下三个案例均在 `codex-cli 0.163.0`（`gpt-6.1-sol`，`effort=medium`）下真实运行并记录，完整过程与关键 `git diff` 见 [`examples/`](./examples/)：

| 案例 | 场景 | 实测结果 | 完整记录 |
| :--- | :--- | :--- | :--- |
| **Case 1（A/B 对比）** | 为 Python `TaskStore` 新增 `search` / `delete` 及单元测试 | 主对话上下文摄入量从 **186 行（7.2 KB）** 降至 **18 行（约 0.7 KB）**，**压缩约 90.3%**；实际改动 `+51` 行，零多余防御代码，6 项测试全部通过（Codex 30 秒 + 翻译约 15 秒） | [01-ab-feature-build.md](./examples/01-ab-feature-build.md) |
| **Case 2（Worktree + 续接）** | 在含未提交改动的仓库中用 `--worktree` 修边界 Bug，再按 `SESSION_ID` 原会话补充 `remaining()` | 两轮共 **252 行（10.4 KB）** 原始日志全部隔离在主对话之外；主工作区零污染；累计精准改动 `+18 / -2` 行（26 秒 + 49 秒） | [02-worktree-bugfix-resume.md](./examples/02-worktree-bugfix-resume.md) |
| **Case 3（自举审阅）** | 用只读 Codex 审阅本插件自身提交（`d392539` → `1c44abf`） | 精准捕获脑补的不存在参数（`resume --color never`）与 `--worktree` 验收盲区，同时过滤掉多余的重型改动建议 | [03-dogfood-hallucination-audit.md](./examples/03-dogfood-hallucination-audit.md) |

---

## 快速开始

### 前置条件

* **系统环境**：macOS 或 Linux（Bash；可选本地看板仅需系统自带 Python 3 标准库）。
* 支持全局插件的 [Google Antigravity](https://antigravity.google) 环境。
* 本机已安装并配置好的 [OpenAI Codex CLI](https://github.com/openai/codex)（官方账号或 `~/.codex/config.toml` 中转站配置均可）。

### 命令行手动安装

1. 将仓库克隆至 Antigravity 全局插件目录并赋予脚本执行权限：

```bash
git clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git ~/.gemini/config/plugins/antigravity-codex-duo
chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh
```

*（如使用 `agy` CLI，也可通过 `agy plugin install ./antigravity-codex-duo` 安装。）*

2. 运行一次零 Token 环境自检：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

3. 在 Antigravity 的 **Customizations** 页面确认 `antigravity-codex-duo` 已启用，之后所有新对话自动生效。

---

## 独立脚本调用参考

`run_codex.sh` 也支持在终端直接调用：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode exec \
  --effort high \
  --cd /path/to/repo \
  --prompt-file /tmp/task.md
```

主要参数与环境变量说明：
* `--mode`：执行模式，支持 `setup`（零 Token 环境自检）、`ui`（启动/查看本地实时看板）、`exec`（默认）、`review`（只读核查）与 `resume`（续接历史会话）。
* `--session`：配合 `--mode resume` 使用的会话 ID（由上一次执行的 `SESSION_ID` 返回；省略时回退为 `--last`）。
* `--conversation`：可选，标记所属对话 ID 以便看板按「本对话」筛选（默认读取 `CODEX_DUO_CONVERSATION_ID`，在 Antigravity 内调用时自动识别）。
* `--model`：可选，指定 Codex 模型名称（默认读取 `CODEX_MODEL`；未设置时自动继承 `~/.codex/config.toml`）。
* `--effort`：可选，推理档位（`low`、`medium`、`high`、`xhigh`、`max`、`ultra`；默认读取 `CODEX_EFFORT`；未设置时继承 `~/.codex/config.toml`）。
* `--cd`：目标工作区目录。
* `--title`：可选，在看板侧边栏展示的简短任务标题（省略时自动从任务书提炼并清理冗长前缀）。
* `--worktree`：在独立托管的 Git worktree 中执行 `exec`（实际目录通过 `EXEC_DIR` 返回）。
* `--out`：自定义 Codex 最终回复的输出文件路径。
* `--no-schema` / `CODEX_DUO_NO_SCHEMA=1`：关闭 `exec` / `resume` 默认启用的 5 字段 `--output-schema` 结构化收口（适合不兼容 Structured Outputs 的中转站）。
* `--no-ui` / `CODEX_DUO_NO_UI=1`：禁用自动拉起本地实时看板。
* `CODEX_DUO_PORT`：本地看板端口（默认 `8765`，仅监听 `127.0.0.1`）。
* `CODEX_DUO_RETENTION_DAYS`：自动清理早于 N 天且未在运行的旧任务目录（默认 `7`，设为 `0` 关闭）。
* `CODEX_BIN`：可选，指定非默认 `PATH` 中的 `codex` 可执行文件路径。

---

## 常见问题（FAQ）

* **接的是第三方中转站 API（没有 ChatGPT 5h 额度），能直接用吗？**
  完全可以。插件直接沿用你本机 `~/.codex/config.toml` 配置，不依赖官方 5h/7d 额度接口，看板里的「本对话 / 今日 Token 与缓存命中率」全部从官方事件流本地统计，对按量计费的中转站非常实用。
* **如果我的中转站或旧版 `codex` 不支持 `--output-schema` 报错怎么办？**
  调用时加 `--no-schema`，或在 shell 环境里加 `export CODEX_DUO_NO_SCHEMA=1` 即可回退为纯文本输出。
* **Antigravity 主控用 Claude（不是 Gemini）也能用吗？**
  可以，插件不绑定任何特定主控模型，Gemini、Claude 等均可直接使用。
* **首次执行时 Antigravity 提示沙箱权限确认正常吗？**
  正常。`codex` 运行需要访问网络与 `~/.codex` 配置目录，在弹窗中选择放行脚本即可，无需关闭全局安全保护。
* **如何更新、自测和卸载？**
  * 更新：`git -C ~/.gemini/config/plugins/antigravity-codex-duo pull`
  * 跑离线回归测试：`python3 -m unittest discover -s ~/.gemini/config/plugins/antigravity-codex-duo/tests -v`
  * 卸载：删除 `~/.gemini/config/plugins/antigravity-codex-duo`（如需清理缓存可一并删除 `~/.cache/antigravity-codex-duo`）。

---

## 目录结构

```text
antigravity-codex-duo/
├── .github/workflows/test.yml                     # CI：Bash/Node 语法 + 纯标准库 unittest
├── plugin.json                                    # Antigravity 插件元数据
├── README.md                                      # 英文文档
├── README.zh-CN.md                                # 中文文档
├── LICENSE                                        # MIT 开源协议
├── docs/assets/                                   # 本地工作台高清实景截图
├── examples/                                      # 真实案例与量化对比记录
├── tests/
│   └── test_duo.py                                # 零依赖离线 unittest 回归测试
├── rules/
│   └── AGENTS.md                                  # 轻量常驻规则（路由、档位确认、防污染、diff 质检）
├── sidecars/
│   └── dashboard/
│       ├── sidecar.json                           # 零 MCP 的 Antigravity 原生侧边栏面板声明
│       └── main.mjs                               # 轻量 Node 侧边栏代理（直接复用 dashboard.py）
└── skills/
    └── antigravity-codex-duo/
        ├── SKILL.md                               # 按需加载的完整协作手册
        └── scripts/
            ├── run_codex.sh                       # setup/ui/exec/review/resume 轻量封装脚本
            ├── report.schema.json                 # exec/resume 默认 5 字段结构化输出约束
            └── dashboard.py                       # 零依赖本地实时浅色工作台（127.0.0.1）
```

---

## 安全与隐私说明

* **本地编排，无额外中转服务**：所有脚本均在本机运行，仅复用用户已配置的 Antigravity 与 Codex CLI 凭据；模型推理仍直接连接各自配置的云端服务。
* **零遥测、纯本地界面**：不包含任何第三方后端、数据收集或外部 CDN 资源，看板严格仅监听 `127.0.0.1`。
* **最小权限沙箱**：编码模式受限于 `workspace-write` 沙箱（`--approve-for-me`），审阅模式强制启用 `read-only` 只读沙箱。

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
