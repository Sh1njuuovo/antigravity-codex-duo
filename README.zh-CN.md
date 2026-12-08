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
    Exec -->|"原始日志与输出 -> /tmp"| Translator["独立翻译子窗口<br/>(轻量 Flash Subagent)"]
    Review -->|"原始日志与输出 -> /tmp"| Translator
    Translator -->|"纯事实摘要 + 过度防御预警<br/>(以 git diff HEAD 为准)"| Gemini
```

### 核心机制

1. **双向互补与明确分工**
   * **面向人与视觉的工作归 Gemini**：需求对齐、架构设计、前端页面/UI 视觉（先对齐风格再实现）、高清截图审查、文档撰写及 1–2 个文件的轻量改动由 Gemini 直接完成。
   * **正向执行（`exec` / `resume`）**：Gemini 只定目标、外部契约、允许范围与验收命令（不写伪代码微操 Codex，并内置连续失败 2 次即停下来回报的止损线）；Codex 在 `workspace-write` 沙箱（`--approve-for-me`，可选 `--worktree` 隔离）中落地。
   * **反向幻觉审阅（`review`）**：当 Gemini 输出关键技术方案或直接修改核心逻辑后，调用只读模式的 Codex（`-s read-only`）对照真实代码库核查 API 存在性、类型一致性与逻辑边界。
2. **输出隔离与防污染**
   * `run_codex.sh` 将 Codex 的过程日志与最终回复全部静默写入 `/tmp` 临时文件，主对话窗口仅接收 6 行结构化元信息（包含实际执行目录 `EXEC_DIR` 与会话标识 `SESSION_ID`）。
   * 随后由独立的轻量级 Subagent（`flash`）在 `EXEC_DIR` 中核对 `git status --short`、`git diff HEAD` 及新增文件内容，并结合 `LOG_FILE` 中的命令输出验证结果，剔除冗长表述与无关工程建议，向主窗口回传纯事实摘要及“多余防御代码预警”。
3. **基于 `git diff` 的质检门控与会话换窗**
   * 主模型不直接采信执行器的自述报告，而是亲自核对关键改动文件与被标出的 diff 片段；若发现夹带未要求的防御分支或外围验证脚本，直接裁剪清理或通过 `--mode resume --session <SESSION_ID>` 打回精简。
   * 同一任务内返工优先按 `--session <SESSION_ID>` 续接；跨大阶段切换或隔夜且上阶段已验收时，由 Gemini 基于 `git diff` 写精简交接单直接开新 `exec` 窗口，避免冷缓存重算旧历史。
4. **用户可控的推理档位**
   * 根据任务复杂度灵活指定 Codex 推理强度（`medium` / `high` / `xhigh`）。在当前会话尚未指定档位时，主模型先向用户确认，确认后在会话内沿用。

---

## 为什么选择 Plugin 而非 MCP？

具体表现取决于宿主与 MCP 封装实现，但本项目选择直接通过原生 Plugin 调用 `codex exec`，以换取更低的运维与上下文开销：

| 对比维度 | Antigravity Plugin（Rule + Skill + `codex exec`） | 常见第三方 Codex MCP 封装 |
| :--- | :--- | :--- |
| **Token 开销** | 极低（仅常驻约 15 行规则，完整手册按需加载）。 | 若宿主未做延迟加载，工具 Schema 通常常驻每轮上下文。 |
| **运维复杂度** | 零常驻进程，直接调用官方 `codex` 二进制程序。 | 需额外维护与排查独立的 Node/Python 桥接服务。 |
| **原生能力复用** | 直接使用官方 `exec`、`resume <SESSION_ID>`、`--approve-for-me`、`--worktree` 与只读沙箱。 | 受限于第三方封装层的更新进度与特性覆盖。 |
| **上下文隔离** | 原始输出落盘 `/tmp`，经独立子窗口过滤后再进入主上下文。 | 工具返回值通常直接注入主对话上下文。 |

---

## 任务路由与推理档位建议

| 任务场景 | 主力模型 | 建议 Codex 档位 | 执行模式 |
| :--- | :--- | :--- | :--- |
| 论文阅读、架构设计、前端页面与审图、文档撰写、1–2 个文件的轻量改动 | **Gemini Neon** | 无需调用 | 直接完成 |
| 多文件功能开发、常规 Bug 定位与修复 | **Codex CLI**（Gemini 统筹） | `medium` / `high` | `--mode exec` |
| 大型项目推进、核心算法实现、大范围重构、复杂排错 | **Codex CLI**（Gemini 统筹） | `xhigh` | `--mode exec`（可选 `--worktree`） |
| 核查 Gemini 方案或核心代码是否存在幻觉与边界漏洞 | **Codex CLI**（只读模式） | `high` / `xhigh` | `--mode review` |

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
  --model "${CODEX_MODEL:-gpt-6.1-sol}" \
  --effort high \
  --cd /path/to/repo \
  --prompt-file /tmp/task.md
```

主要参数与环境变量说明：
* `--mode`：执行模式，支持 `setup`（零 Token 环境自检）、`exec`（默认）、`review`（只读核查）与 `resume`（续接历史会话）。
* `--session`：配合 `--mode resume` 使用的会话 ID（由上一次执行的 `SESSION_ID` 返回；省略时回退为 `--last`）。
* `--model`：指定 Codex 模型，默认读取环境变量 `CODEX_MODEL`，未设置时默认 `gpt-6.1-sol`。
* `--effort`：推理档位，支持 `low`、`medium`、`high`、`xhigh`。
* `--cd`：目标工作区目录。
* `--worktree`：在独立托管的 Git worktree 中执行 `exec`（实际目录将通过 `EXEC_DIR` 返回）。
* `--out`：自定义 Codex 最终回复的输出文件路径。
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
├── rules/
│   └── AGENTS.md                                  # 轻量常驻规则（路由、档位确认、防污染、diff 质检）
└── skills/
    └── antigravity-codex-duo/
        ├── SKILL.md                               # 按需加载的完整协作手册
        └── scripts/
            └── run_codex.sh                       # setup/exec/review/resume 轻量封装脚本
```

---

## 安全与隐私说明

* **本地编排，无额外中转服务**：所有编排脚本均在本机运行，仅复用用户已配置的 Antigravity 与 Codex CLI 凭据；模型推理仍直接连接各自配置的云端服务。
* **零遥测与外部代理**：不包含任何第三方后端、数据收集或外部转发逻辑。
* **最小权限沙箱**：编码模式受限于 `workspace-write` 沙箱（`--approve-for-me`），审阅模式强制启用 `read-only` 只读沙箱。

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
