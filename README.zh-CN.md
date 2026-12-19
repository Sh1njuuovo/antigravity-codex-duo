<div align="center">

# Antigravity Codex Duo

**面向 Google Antigravity 的轻量级插件：以零 MCP 架构深度协同 Antigravity 主控 Agent（Gemini、Claude 等）与 OpenAI Codex CLI，实现双向互补与上下文隔离的长期协作工作流。**

[![Platform](https://img.shields.io/badge/Antigravity-Plugin-4285F4?logo=google&logoColor=white)](https://github.com/Sh1njuuovo/antigravity-codex-duo)
[![Runtime](https://img.shields.io/badge/Codex_CLI-Native_Exec-10A37F?logo=openai&logoColor=white)](https://github.com/openai/codex)
[![OS](https://img.shields.io/badge/OS-macOS%20%7C%20Linux-lightgrey)](#前置条件)
[![Architecture](https://img.shields.io/badge/MCP-Zero_Overhead-orange)](#为什么选择-plugin-而非-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

[English](./README.md) | **简体中文**

</div>

---

## 概述

**Antigravity Codex Duo** 将 **Antigravity 主控 Agent**（如 Gemini、Claude，负责架构设计、前端视觉与审图、需求沟通及代码精简）与 **OpenAI Codex CLI**（负责重度代码实现与细节核查）整合为一个全局持久化的 Antigravity 插件。

本方案不引入重型多 Agent 编排框架，也不依赖常驻 MCP 服务，而是基于 Antigravity 原生的 **按需加载 Skill（Progressive Disclosure）**、极简常驻 **Rule** 以及对官方 `codex exec` 的轻量 Bash 封装实现。

### 设计背景与解决的问题

在作者的日常工程实践中，这两类模型呈现出明显的互补特性与常见权衡（具体表现会随模型版本与提示词而变化）：

| 角色 | 核心优势 | 常见短板 |
| :--- | :--- | :--- |
| **Gemini Neon** | 全局架构规划、复杂需求拆解、前端页面与视觉审查、清晰的自然语言沟通、面向简洁实现的代码裁剪。 | 在底层 API 签名、具体字段名称或隐蔽边界条件上偶发事实性幻觉。 |
| **Codex CLI (GPT)** | 边界明确的多文件实现、复杂重构、本地迭代排错以及严谨的细节核查。 | 表达冗余且过度工程化，容易引入不必要的防御性代码（多余 `try/except`、兜底分支）及未要求的外围验证脚本（冒烟测试、探针、SHA-256 校验清单等）。 |

此外，多模型协作中还存在一个容易被忽视的问题——**上下文风格污染（In-Context Tone Contagion）**：若将 Codex 的长篇原始输出直接注入主模型对话窗口，不仅会迅速消耗上下文预算，还会导致主模型在后续回复中模仿其冗长晦涩的表达风格。

Antigravity Codex Duo 通过 **双向协同**、**独立窗口脱水翻译** 与 **基于 `git diff` 的质检门控** 解决上述问题。

---

## 系统架构

```mermaid
flowchart LR
    User["用户"] <-->|"清晰简洁的交互"| Gemini["Gemini Neon<br/>总指挥 / 前端视觉 / 质检"]
    Gemini -->|"1. 极简任务书 + 实现红线"| Exec["Codex CLI (exec / resume)<br/>沙箱: workspace-write"]
    Gemini -->|"2. 反向事实核查"| Review["Codex CLI (review)<br/>沙箱: read-only"]
    Exec -->|"原始日志与输出 -> ~/.cache"| Translator["独立翻译子窗口<br/>(轻量 Flash Subagent)"]
    Review -->|"原始日志与输出 -> ~/.cache"| Translator
    Translator -->|"纯事实摘要 + 过度防御预警<br/>(以 git diff HEAD 为准)"| Gemini
```

### 核心机制

1. **双向互补与明确分工（思考把关归主控，实质干活归 Codex）**
   * **主控负责对齐、文档与微改动**：需求对齐、读论文与大仓库、架构设计、文档撰写、前端动工前的视觉对齐与完成后的高清截图验收（不把几 MB 大图塞进 Codex 会话），以及几行以内的微改动（避免白交 Codex 冷启动开销）。
   * **正向执行（`exec` / `resume`）**：所有实质性的前后端代码实现、修 Bug、补单测与模块重构一律由主控下发边界清晰的任务书（不写伪代码微操，内置连续失败 2 次即停的止损线），交给 Codex 在 `workspace-write` 沙箱（`--approve-for-me`，可选 `--worktree`）中落地。
   * **反向幻觉审阅（`review` — 证伪优先 + 复查收敛）**：当主控 Agent 输出关键技术方案或直接修改核心逻辑后，调用只读模式的 Codex（`-s read-only`），要求其主动构造反例核查 API 幻觉与逻辑边界；针对已修复问题的二轮复查（`recheck`）严格收敛范围，只核对原问题关闭与直接回归，避免无限新开无关次要意见。
2. **输出隔离与防污染**
   * `run_codex.sh` 将 Codex 的过程日志与最终回复全部静默写入 `~/.cache/antigravity-codex-duo/runs/` 下的任务目录，主对话窗口仅接收精简的结构化元信息（包含 `RUN_ID`、`DASHBOARD_URL`、实际生效的模型/档位、`EXEC_DIR`、`SESSION_ID` 与产物路径）。
   * 随后由独立的轻量级 Subagent（`flash`）在 `EXEC_DIR` 中核对 `git status --short`、`git diff HEAD` 及新增文件内容，并结合 `LOG_FILE` 中的命令输出验证结果，剔除冗长表述与无关工程建议，向主窗口回传纯事实摘要及“多余防御代码预警”。
3. **基于 `git diff` 的质检门控与会话换窗**
   * 主模型不直接采信执行器的自述报告，而是亲自核对关键改动文件与被标出的 diff 片段；若发现夹带未要求的防御分支或外围验证脚本，直接裁剪清理（改完代码后必重跑原验证命令）或通过 `--mode resume --session <SESSION_ID>` 打回精简。
   * 同一任务内返工优先按 `--session <SESSION_ID>` 续接；跨大阶段切换或隔夜且上阶段已验收时，由主控基于 `git diff` 写精简交接单直接开新 `exec` 窗口，避免冷缓存重算旧历史。
4. **不写死模型：自由选型与动态任务定向**
   * `run_codex.sh` 默认继承本机 `~/.codex/config.toml` 配置（如 `gpt-6.3-astra`、`gpt-6.2-sol` 或未来新模型），不强制降级。用户随时可主动点名模型和推理强度，也可交由主控按下方 L0–L3 任务分级自动推荐。
5. **本地实时可视化看板（打破黑盒、零 Token 消耗）**
   * 基于官方公开的 `codex exec --json` 事件流与纯 Python 3 标准库实现（`dashboard.py`，仅绑定 `127.0.0.1:8765`）。
   * 每次派单自动拉起并返回可点击的 `DASHBOARD_URL`，在极简浅色工作台里实时展示任务书、正在执行的命令与退出码、文件改动、Token/缓存命中率以及实时 `git diff`——全程不往主对话灌入一行原始日志。

---

## 为什么选择 Plugin 而非 MCP？

具体表现取决于宿主与 MCP 封装实现，但本项目选择直接通过原生 Plugin 调用 `codex exec`，以换取更低的运维与上下文开销：

| 对比维度 | Antigravity Plugin（Rule + Skill + `codex exec`） | 常见第三方 Codex MCP 封装 |
| :--- | :--- | :--- |
| **Token 开销** | 极低（仅常驻约 15 行规则，完整手册按需加载）。 | 若宿主未做延迟加载，工具 Schema 通常常驻每轮上下文。 |
| **运维复杂度** | 零常驻进程，直接调用官方 `codex` 二进制程序。 | 需额外维护与排查独立的 Node/Python 桥接服务。 |
| **原生能力复用** | 直接使用官方 `exec`、`resume <SESSION_ID>`、`--approve-for-me`、`--worktree` 与只读沙箱。 | 受限于第三方封装层的更新进度与特性覆盖。 |
| **上下文隔离** | 原始输出落盘 `~/.cache/antigravity-codex-duo/runs/`，经独立子窗口过滤后再进入主上下文。 | 工具返回值通常直接注入主对话上下文。 |

---

## 任务路由与模型/档位自动定向

用户随时可在对话中直接指定任意模型和推理强度；未指定时，主控按以下 4 级任务复杂度自动定向推荐（不写死具体版本号，动态匹配本机最新配置）：

| 任务分级 | 典型场景 | 推荐模型角色 | 推荐推理强度 | 执行模式 |
| :--- | :--- | :--- | :--- | :--- |
| **L0：主控直办** | 论文/大仓库理解、架构设计、文档撰写、前端视觉对齐与高清审图、几行以内微改动 | **Antigravity 主控直接完成**（避开冷启动开销） | — | 直接完成 |
| **L1：轻量干活 / 复查收敛** | 局部修 Bug、补单测、单文件实质性逻辑改动、二轮 `recheck` 复查 | 速度型模型（如 `sol` 系列）或 `config.toml` 默认模型 | `low` / `medium` | `--mode exec` / `review` |
| **L2：标准开发 / 首轮审阅** | 前后端功能开发（前端先对齐视觉）、多文件常规重构、首轮只读幻觉审阅 | `config.toml` 当前主力模型（如 `gpt-6.3-astra` / `gpt-6.2-sol`） | `medium` / `high` | `--mode exec` / `review` |
| **L3：高难攻坚 / 大型重构** | 大型多模块重构、复杂算法与并发排错、高风险设计证伪审阅 | 本机最新旗舰模型（如 `gpt-6.3-astra`） | `high` / `xhigh`（极难且确认后可用 `max`） | `--mode exec`（`--worktree`）/ `review` |

---

## 实测案例与量化对比

以下三个案例均在 `codex-cli 0.163.0`（`gpt-6.1-sol`，`effort=medium`）下真实运行并记录，实测运行记录与关键 `git diff` 见 [`examples/`](./examples/)：

| 案例 | 场景 | 实测结果 | 完整记录 |
| :--- | :--- | :--- | :--- |
| **Case 1（A/B 对比）** | 为 Python `TaskStore` 新增 `search` / `delete` 及单元测试 | 主对话上下文摄入量从 **186 行（7.2 KB）** 降至 **18 行（约 0.7 KB）**，**压缩约 90.3%**；实际改动 `+51` 行，零冗余防御代码，6 项测试全部通过（Codex 30 秒 + 翻译约 15 秒） | [01-ab-feature-build.md](./examples/01-ab-feature-build.md) |
| **Case 2（Worktree + 续接）** | 在含未提交改动的仓库中用 `--worktree` 修边界 Bug，再按 `SESSION_ID` 原会话补充 `remaining()` | 两轮共 **252 行（10.4 KB）** 原始日志全部隔离在 `/tmp`；主工作区零污染；累计精准改动 `+18 / -2` 行（26 秒 + 49 秒） | [02-worktree-bugfix-resume.md](./examples/02-worktree-bugfix-resume.md) |
| **Case 3（自举审阅）** | 用只读 Codex 审阅本插件自身提交（`d392539` → `1c44abf`） | 精准捕获 Gemini 脑补的不存在参数（`resume --color never`）与 `--worktree` 验收盲区，同时过滤掉多余的重型改动建议 | [03-dogfood-hallucination-audit.md](./examples/03-dogfood-hallucination-audit.md) |

---

## 快速开始

### 前置条件

* **系统环境**：macOS 或 Linux（Bash）。
* 支持全局插件的 [Google Antigravity](https://antigravity.google) 环境。
* 本机已安装并完成登录的 [OpenAI Codex CLI](https://github.com/openai/codex)（已在 `codex-cli 0.163.0` 上实测通过 `setup`、`exec`、`review` 与 `resume` 模式）。

### 安装步骤

#### 方式一：一句话 Prompt 自动安装（推荐）

直接把下面这句话发给 **Antigravity**（App、IDE 或 `agy` CLI），即可全自动完成拉取、赋权并验证本机环境与当前默认模型：

```text
请帮我把 https://github.com/Sh1njuuovo/antigravity-codex-duo.git 克隆到 ~/.gemini/config/plugins/antigravity-codex-duo，执行 chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh，然后运行一次 --mode setup 检查本机 Codex CLI 和当前默认模型配置。
```

#### 方式二：命令行手动安装

1. 将本仓库克隆至 Antigravity 全局插件目录并赋予脚本执行权限（也可用 `ln -s` 软链接，方便后续 `git pull` 原地更新）：

```bash
git clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git ~/.gemini/config/plugins/antigravity-codex-duo
chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh
```

*（如使用 `agy` CLI，也可通过 `agy plugin install ./antigravity-codex-duo` 安装。）*

2. 运行一次零 Token 环境自检：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

3. 在 Antigravity 的 **Customizations** 页面确认 `antigravity-codex-duo` 处于启用状态。此后所有新建对话均自动生效，无需手动引入。

4. *（可选）* 在 `~/.codex/AGENTS.md` 中添加以下约束，作为 Codex 侧的双重保障：

```markdown
遵循最小必要实现原则，避免过度防御性编程，不要为已知且受控的输入添加冗余校验、异常捕获、兜底逻辑或兼容性分支；优先使用简单、直接、清晰的实现。除非用户明确要求，不要自行编写冒烟测试、探针脚本、SHA-256 哈希校验、manifest 清单或其他外围审计脚本，验证只跑最直接的必要命令。
```

---

## 使用示例

安装完成后，在任意新对话中直接描述任务即可：

* **常规功能开发**
  > 先与我对齐实现方案，随后调用 Codex（`high`）完成编码，并在汇报前审核 `git diff`。
* **大范围重构**
  > 本次涉及多模块重构，请使用 Codex（`xhigh`）配合 worktree 执行，并清理所有非必要的防御性代码。
* **反向幻觉核查**
  > 请用只读模式的 Codex（`high`）审阅刚才的技术方案，重点检查 API 幻觉与边界条件遗漏。

### 独立脚本调用参考

`run_codex.sh` 亦支持在终端中直接调用：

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
* `--model`：可选，指定 Codex 模型名称（默认读取环境变量 `CODEX_MODEL`；均未设置时自动继承 `~/.codex/config.toml` 默认模型）。
* `--effort`：可选，推理档位（`low`、`medium`、`high`、`xhigh`、`max`、`ultra`；默认读取 `CODEX_EFFORT`；均未设置时继承 `~/.codex/config.toml`）。
* `--cd`：目标工作区目录。
* `--worktree`：在独立托管的 Git worktree 中执行 `exec`（实际目录将通过 `EXEC_DIR` 返回）。
* `--out`：自定义 Codex 最终回复的输出文件路径。
* `--no-schema` / `CODEX_DUO_NO_SCHEMA=1`：关闭 `exec` / `resume` 默认启用的 5 字段 `--output-schema` 结构化收口（适合不兼容 Structured Outputs 的中转站）。
* `--no-ui` / `CODEX_DUO_NO_UI=1`：禁用自动拉起本地实时看板。
* `CODEX_DUO_PORT`：本地看板端口（默认 `8765`，仅监听 `127.0.0.1`）。
* `CODEX_DUO_RETENTION_DAYS`：自动清理早于 N 天且未在运行的旧任务目录（默认 `7`，设为 `0` 关闭）。
* `CODEX_BIN`：可选，指定非默认 `PATH` 中的 `codex` 可执行文件路径。

---

## 目录结构

```text
antigravity-codex-duo/
├── plugin.json                                    # Antigravity 插件元数据
├── README.md                                      # 英文文档
├── README.zh-CN.md                                # 中文文档
├── LICENSE                                        # MIT 开源协议
├── examples/                                      # 真实案例与量化对比记录
├── tests/
│   └── test_duo.py                                # 零依赖离线 unittest 回归测试
├── rules/
│   └── AGENTS.md                                  # 轻量常驻规则（路由、档位确认、防污染、diff 质检）
└── skills/
    └── antigravity-codex-duo/
        ├── SKILL.md                               # 按需加载的完整协作手册
        └── scripts/
            ├── run_codex.sh                       # setup/ui/exec/review/resume 轻量封装脚本
            ├── report.schema.json                 # exec/resume 默认 5 字段结构化输出约束
            └── dashboard.py                       # 零依赖本地实时浅色看板（127.0.0.1）
```

---

## 安全与隐私说明

* **本地编排，无额外中转服务**：所有编排脚本均在本机运行，仅复用用户已配置的 Antigravity 与 Codex CLI 凭据；模型推理仍直接连接各自配置的云端服务。
* **零遥测与外部代理**：不包含任何第三方后端、数据收集或外部转发逻辑。
* **最小权限沙箱**：编码模式受限于 `workspace-write` 沙箱（`--approve-for-me`），审阅模式强制启用 `read-only` 只读沙箱。

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
