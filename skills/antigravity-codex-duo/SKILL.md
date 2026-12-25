---
name: antigravity-codex-duo
description: >-
  Orchestrate the local Codex CLI from the Antigravity lead agent for heavy
  multi-file coding, refactoring, hard debugging, or read-only falsification-first
  hallucination audits of plans and code. Use whenever delegating implementation
  to Codex, resuming a Codex session, checking local Codex setup, or running a
  read-only fact-check/review while keeping Codex's raw output isolated from the
  main chat.
---

# Antigravity Codex Duo Playbook

由主控 Agent（Antigravity）通过本机 `codex exec` 调度 Codex CLI 完成硬核编码与只读查错，同时严格隔离 Codex 原始输出，防止生硬套话和过度防御代码污染主对话。

脚本路径：
`~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh`

## 环境自检（零 Token）

首次使用、换了新模型或怀疑本机 Codex CLI 不可用时，先运行一次快速自检：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

- **不写死任何模型**：不传 `--model` / `--effort` 时，脚本自动继承本机 `~/.codex/config.toml` 的默认模型与推理强度（也可通过环境变量 `CODEX_MODEL` / `CODEX_EFFORT` 或命令行参数覆盖，通过 `CODEX_BIN` 指定非默认 `codex` 路径）。
- **权限说明**：`codex` 需要访问网络和 `~/.codex` 配置；若运行脚本被沙箱拦截，向用户说明原因，由用户在权限设置中决定是否放行该脚本，不要擅自绕过安全限制。

## 第一步：模型与推理强度定向路由

**用户优先**：只要用户主动指定了模型或推理强度（例如“用 `gpt-6.3-astra` `xhigh`”或“用默认模型 `medium`”），直接按用户要求执行，并在本对话内沿用。

**自动定向推荐（用户未指定时）**：按任务复杂度分级匹配本机当前可用模型（可参考 `--mode setup` 输出或 `~/.codex/config.toml`）：

| 任务分级 | 典型场景 | 推荐模型角色 | 推荐推理强度 | 是否需先确认 |
| :--- | :--- | :--- | :--- | :--- |
| **L0：主控直办** | 读论文/大仓库、方案与架构讨论、文档文案、前端视觉对齐与高清审图、几行以内的微改动与单条常规命令 | **不调 Codex**（主控直接完成，避免冷启动开销） | — | — |
| **L1：轻量干活 / 二轮复查** | 局部修 Bug、补单测、单文件实质性逻辑改动、二轮 `recheck` 复查 | 速度型模型（如 `sol` 系列）或 `config.toml` 默认模型 | `low` / `medium` | 若本对话已定档位可直接报备执行；首次调用一句话确认 |
| **L2：标准开发 / 首轮查错** | 前后端功能实现（前端先由主控对齐视觉）、多文件常规重构、首轮只读查错审阅（`review`） | `config.toml` 当前主力模型（如旗舰 `astra` 或 `sol`） | `medium` / `high` | 首次调用简短确认，确认后本对话沿用 |
| **L3：高难攻坚 / 大型重构** | 大型多模块重构、复杂算法与并发排错、高风险方案反向挑错 | 本机最新旗舰模型（如 `gpt-6.3-astra`） | `high` / `xhigh`（极难且用户同意时可用 `max`） | **必须先向用户确认**模型与高档推理强度 |

## 第二步：写极简任务书并派单

把任务书写入临时文件（例如 `/tmp/codex-task.md`）。编写原则：
- **定目标与边界，不写伪代码微操**：写清要解决什么问题、对外接口要求、禁止改动范围与验收命令；不要替 Codex 写内部 `if/else` 伪代码或变量名，把内部实现空间留给 Codex。
- **内置止损**：明确要求连续失败 2 次或遇到需求歧义时立刻停下来汇报卡点，不要盲猜或重构无关代码。

脚本会自动附带通用精简纪律，任务书本身只需写清 4 项：

```markdown
## 目标
（用 1-3 句直白的话说清要实现或核查什么）

## 允许涉及的范围
（列出具体文件或目录，不写泛泛的“整个仓库”）

## 约束与禁止项
（只列本次任务特有的业务约束；若连续 2 次尝试失败或存在需求歧义，立即停止并汇报卡点）

## 唯一验证方式
（给出 1-2 条最直接的验证命令，例如 pytest tests/test_foo.py；若只需改代码不跑命令则写“无需运行额外脚本”）
```

### 模式 A：正向执行（写代码 / 重构 / 修 Bug）

使用 `run_command`（建议 `WaitMsBeforeAsync=3000`）启动脚本；脚本会在 0.2 秒内自动拉起本地实时看板（默认 `http://127.0.0.1:8765`）并打印 `DASHBOARD_URL`。若任务转入后台，主控立刻把该链接发给用户以便实时围观（如 Antigravity 原生侧边栏面板已运行，也可附带 `[Codex Duo](sidecar://antigravity-codex-duo/dashboard/)` 一键在侧边栏打开），然后等待完成通知（不要轮询）：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode exec \
  --effort high \
  --title "6-16字动宾短标题" \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-task.md
```

*(每次派单请传 `--title`，用 6-16 字动宾短标题概括动作核心，如“实现限流滑动窗口”、“复查并发边界”，不带“为某某项目”前缀，方便在侧边栏一眼分辨任务。需要指定特定模型时追加 `--model <slug>`；不传则自动使用 `~/.codex/config.toml` 当前默认模型。`exec`/`resume` 默认启用 `report.schema.json` 精简结构化收口，如中转站不兼容可加 `--no-schema` 或 `CODEX_DUO_NO_SCHEMA=1` 关闭。可通过 `--no-ui` 或 `CODEX_DUO_NO_UI=1` 禁用看板，`CODEX_DUO_PORT` 修改端口，`--mode ui` 手动打开看板。)*

- 大范围高风险重构或脏工作区可追加 `--worktree`，在独立 Git worktree 中执行。脚本输出的 `EXEC_DIR` 和 `SESSION_ID` 会标明实际执行目录与本次会话 ID；验收通过后，由主控把改动合回主仓库并提醒清理临时 worktree，避免长期残留。
- **续接 vs 开新窗规则**：
  - **同一任务内返工/小改**：用 `--mode resume` 并优先传入上次返回的 `--session <SESSION_ID>`（**注意：`resume` 仅用于续接 `exec` 会话；`review` 会话是只读的，要改代码请新开 `exec`**）：
    ```bash
    ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
      --mode resume \
      --session <SESSION_ID> \
      --effort medium \
      --title "返工简短标题" \
      --cd <EXEC_DIR> \
      --prompt-file /tmp/codex-fix.md
    ```
  - **跨大阶段切换，或隔夜/长时间中断且上一阶段已验收**：不要背着庞大的冷缓存历史硬 `resume`，由主控 Agent 基于现有产物和 `git diff` 写一份精简交接单，直接开全新 `--mode exec` 窗口。

### 模式 B：只读查错（反顺从挑错 + 复查收敛）

当主控 Agent 刚出了关键技术方案、或直接改了核心代码，需要核查是否存在虚构 API、参数错配、边界漏判或逻辑漏洞时：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode review \
  --effort high \
  --title "只读查错简短标题" \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-review.md
```

- `--mode review` 强制使用 `-s read-only` 沙箱，绝不修改工作区文件。
- **首轮查错**：不要用“测试都过了，请确认通过”这类引导句；在任务书里列出核心前提与高风险边界，要求 Codex 主动找能打穿方案或代码的具体反例。
- **二轮复查**：修完上一轮问题后再做复查时，在任务书里明确标注“本轮为 recheck 复查”，列出已修复的上一轮问题清单，要求只核查原问题是否修好及有无直接回归，禁止不断新开无关的次要建议。

## 第三步：独立小窗口翻译（严禁直接读原始长输出）

`run_codex.sh` 结束后，只会向主对话打印精简元信息（`RUN_ID`、`DASHBOARD_URL`、`STATUS`、`MODE/MODEL/EFFORT`、`EXEC_DIR`、`SESSION_ID`、`OUTPUT_FILE`、`LOG_FILE`，以及存在时的 `COMMANDS_FILE`、`STATUS_FILE`）。

**失败处理**：若 `STATUS=failed`（或开启 `--worktree` 但 `EXEC_DIR=UNKNOWN`），**严禁在主对话直接读取原始日志或输出“未发现实质问题”/“通过”**；一律用下方独立小窗口按失败模板提炼原因：
> 读取 `<COMMANDS_FILE>`（若不存在则读 `<LOG_FILE>` 末尾）以及同目录下的 `stderr.log` 和 `<OUTPUT_FILE>`，只用最平实的大白话概括失败原因与卡点位置，**严禁贴原始堆栈或原样引用 Codex 措辞，总篇幅严控在 5 行 / 300 字以内**。

**严禁在主对话直接 `read_file` 或 `cat` 整份 `OUTPUT_FILE` 或 `LOG_FILE`**，以免 Codex 的生硬表达污染主对话上下文。

立即调用 `invoke_subagent` 启动一个独立轻量窗口进行脱水改写：
- `TypeName`: `"research"`
- `Model`: `"flash"`
- `Role`: `"Codex Output Translator"`
- `Prompt`（按模式二选一）：

**模式 A（编码结果翻译）**：
> 读取 `<OUTPUT_FILE>`，优先对照 `<COMMANDS_FILE>` 核实真实执行的验证命令与结果（若无则查 `<LOG_FILE>`）；再核对工作区改动：在实际执行目录 `<EXEC_DIR>` 运行 `git status --short` 和 `git diff HEAD`（如有未跟踪的新文件一并读取其内容；若受目录权限限制无法执行 `git`，改读 `<STATUS_FILE>` 及同目录下的 `diff.stat`、`diff.patch`）。
> 要求：全部用最平实直白的大白话改写，彻底去掉 Codex 的生硬工程术语和套话，**严禁原样引用 Codex 的原句段落、英文小标题或术语，总篇幅严控在 12 行 / 800 字以内**，按以下 4 项输出：
> 1. 改动文件（以 git status / diff 为准）
> 2. 核心改动（不超过 4 条纯事实）
> 3. 验证命令及真实结果
> 4. 多余代码检查：检查 diff 和新文件里有没有受控内部输入的多余异常捕获、无意义兼容分支、未要求的额外检查脚本、或未要求新建/改写的文档与大段注释。**如果没有发现，只写“无”一个字，绝不要复读任何检查项名称**；如果有，直接点名文件和行号。

**模式 B（只读查错结果翻译）**：
> 读取 `<OUTPUT_FILE>`（如有需要可对照 `<COMMANDS_FILE>`）。把 Codex 的意见彻底改写成最平实直白的大白话清单，**严禁原样引用 Codex 的原句段落、英文小标题或术语，总篇幅严控在 15 行 / 1,000 字以内**（无论原文多长，只提炼最关键的事实，去掉所有生硬工程术语和防御套话）：
> 1. 只保留**真实存在的错误、虚构 API/字段、类型错配、逻辑漏洞**，以及**针对外部不可信输入的必要校验或缺陷回归测试建议**（附文件路径和行号）。
> 2. 直接丢弃与当前任务无关的外围检查脚本建议和多余防御建议；若本轮为复查（recheck），同时丢弃与原问题无关的新增次要意见。
> 3. 如果没有实质问题，直接回复“未发现实质问题”。

## 第四步：主控质检裁剪与汇报

1. 根据小窗口回传的简报，对关键改动文件或被标出多余代码的位置，由主控 Agent 亲自核对对应文件/diff：
   - 若存在多余异常捕获、无关脚本或未要求的文档，由主控直接精简删除，或写几句精简指令用 `--mode resume --session <SESSION_ID>` 打回让 Codex 删干净。
   - 若是只读查错发现了真实漏洞，由主控修正方案或代码。
   - **修改后必须重验**：只要主控在验收阶段直接改动了代码，必须重新运行任务书中的原验证命令，确认针对最终版本通过后再汇报。
2. 确认干净可用后，用简洁直白的大白话向用户汇报：**改了什么、验证结果、还有没有需要注意的点**。
   - **可选内联交付卡片**：对于实质性的多文件实现或重要重构，在支持 `generative_ui` 的 Antigravity 对话中，可将本次验收摘要写成一张紧凑的无外框内联 HTML 卡片（透明融底、自适应浅/深主题、高度控制在 260px 以内，展示状态、模型与耗时、改动文件、验证结果及本轮 Token/缓存命中率），通过 `<agent-embed>` 随文字一起呈现；简单小改或纯问答无需画卡片，避免喧宾夺主。
3. 若本对话已结束一个大阶段，或累计派单达 5–6 次，顺手提醒用户用 `/compact` 压缩或开新对话保持主控清晰度。
