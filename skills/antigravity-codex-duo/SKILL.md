---
name: antigravity-codex-duo
description: >-
  Orchestrate the local Codex CLI from the Antigravity lead agent for heavy
  multi-file coding, refactoring, hard debugging, or read-only hallucination audits
  of plans and code. Use whenever delegating implementation to Codex, resuming a
  Codex session, checking local Codex setup, or running a read-only fact-check/review
  while keeping Codex's raw output isolated from the main chat.
---

# Antigravity Codex Duo Playbook

由主控 Agent（Antigravity）通过本机 `codex exec` 调度 Codex CLI 完成硬核编码与反向幻觉核查，同时隔离 Codex 原始输出，防止黑话和过度工程污染主对话。

脚本路径：
`~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh`

## 环境自检（零 Token）

首次使用或怀疑本机 Codex CLI 不可用时，先运行一次快速自检：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

- 默认模型定义在 `run_codex.sh` 中，可通过环境变量 `CODEX_MODEL` 覆盖，通过 `CODEX_BIN` 指定非默认 `codex` 路径。
- **权限说明**：`codex` 需要访问网络和 `~/.codex` 配置；若运行脚本被沙箱拦截，向用户说明原因，由用户在权限设置中决定是否放行该脚本，不要擅自绕过安全限制。

## 第一步：确认模型与推理档位

如果当前对话里用户尚未指定 Codex 档位，先用一句话向用户确认：
- 模型：沿用脚本默认模型（或用户指定的 `CODEX_MODEL` / `--model`）
- 推理档位：小型/常规任务建议 `medium` 或 `high`，大型/高难任务建议 `xhigh`

用户确认后，本对话内直接沿用，不再重复询问。

## 第二步：写极简任务书并派单

把任务书写入临时文件（例如 `/tmp/codex-task.md`）。编写原则：
- **定目标与边界，不写伪代码微操**：写清要解决什么问题、外部接口契约、禁止改动范围与验收命令；不要替 Codex 写内部 `if/else` 伪代码或变量名，把内部实现空间留给 Codex。
- **内置止损线**：明确要求连续失败 2 次或遇到需求歧义时立刻停下来汇报卡点，不要盲猜或重构无关代码。

脚本会自动注入通用红线（极简实现、禁止仪式感验证、禁止大日志灌水），任务书本身只需写清 4 项：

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

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode exec \
  --effort high \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-task.md
```

*(仅在需要临时覆盖脚本默认模型时追加 `--model <model>`。)*

- 大范围高风险重构或脏工作区可追加 `--worktree`，在独立 Git worktree 中执行。脚本输出的 `EXEC_DIR` 和 `SESSION_ID` 会标明实际执行目录与本次会话 ID。
- **续接 vs 开新窗规则**：
  - **同一任务内返工/小改**：用 `--mode resume` 并优先传入上次返回的 `--session <SESSION_ID>`（避免并发时 `--last` 续错会话）：
    ```bash
    ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
      --mode resume \
      --session <SESSION_ID> \
      --effort high \
      --cd <EXEC_DIR> \
      --prompt-file /tmp/codex-fix.md
    ```
  - **跨大阶段切换，或隔夜/长时间中断且上一阶段已验收**：不要背着庞大的冷缓存历史硬 `resume`，由主控 Agent 基于现有产物和 `git diff` 写一份精简交接单，直接开全新 `--mode exec` 窗口。

### 模式 B：反向审阅（用 Codex 抓主控的幻觉）

当主控 Agent 刚出了关键技术方案、或直接改了核心代码，需要核查是否存在虚构 API、参数错配、边界漏判或逻辑漏洞时：

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode review \
  --effort high \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-review.md
```

- `--mode review` 强制使用 `-s read-only` 沙箱，绝不修改工作区文件。

## 第三步：独立小窗口翻译（严禁直接读原始长输出）

`run_codex.sh` 结束后，只会向主对话打印 6 行元信息（`STATUS`、`MODE/MODEL/EFFORT`、`EXEC_DIR`、`SESSION_ID`、`OUTPUT_FILE`、`LOG_FILE`）。

**失败兜底规则**：若 `STATUS=failed`（或开启 `--worktree` 但 `EXEC_DIR=UNKNOWN`），让独立小窗口只读取 `<LOG_FILE>` 末尾报错并汇报失败原因，**严禁在未完成时输出“未发现实质问题”或“通过”**。

**严禁在主对话直接 `cat` 整份 `OUTPUT_FILE` 或 `LOG_FILE`**，以免 Codex 的官僚黑话污染主对话上下文。

立即调用 `invoke_subagent` 启动一个独立轻量窗口进行脱水翻译：
- `TypeName`: `"research"`
- `Model`: `"flash"`
- `Role`: `"Codex Output Translator"`
- `Prompt`（按模式二选一）：

**模式 A（编码结果翻译）**：
> 读取 `<OUTPUT_FILE>`，并在实际执行目录 `<EXEC_DIR>` 运行 `git status --short` 和 `git diff HEAD`（如有未跟踪的新文件，一并读取其内容）；同时对照 `<LOG_FILE>` 中的实际命令输出确认验证结果。请用最直白的人话，严格按以下 4 项输出不超过 15 行的摘要，过滤掉所有官僚黑话和客套：
> 1. 实际改动与新增文件（以 git status / git diff HEAD 为准）
> 2. 核心逻辑改动（不超过 5 条纯事实）
> 3. 验证命令及日志里的真实结果
> 4. 私货警报：检查 diff 和新文件里有没有出现受控内部输入的多余 try/except、无意义 fallback、未要求的冒烟测试、探针、SHA-256 校验或 manifest；如果有，直接点名文件和行号。

**模式 B（反向审阅结果翻译）**：
> 读取 `<OUTPUT_FILE>`。把 Codex 的审阅意见翻译成纯事实人话清单：
> 1. 保留**真实存在的幻觉、API/字段错配、类型错误、明确 Bug、逻辑矛盾**，以及**针对外部不可信输入的必要校验或针对缺陷的回归测试建议**（附文件路径和行号）。
> 2. **丢弃**与当前任务无关的仪式感工程建议（如未要求的冒烟测试、探针、SHA-256 清单、或受控内部参数的冗余防御日志）。
> 3. 如果没有真问题，直接回复“未发现实质问题”。

## 第四步：主控质检裁剪与汇报

1. 根据小窗口回传的摘要，对关键改动文件或被标出“私货警报”的位置，由主控 Agent 亲自核对对应文件/diff：
   - 若存在多余防御代码或仪式感校验，由主控直接精简删除，或写几句精简指令用 `--mode resume --session <SESSION_ID>` 打回让 Codex 删干净。
   - 若是反向审阅发现了真实幻觉/Bug，由主控修正方案或代码。
   - **修改后必须重验**：只要主控在验收阶段直接改动了代码，必须重新运行任务书中的原验证命令，确认针对最终版本通过后再汇报。
2. 确认干净可用后，用简洁人话向用户汇报：**改了什么、验证结果、还有没有需要注意的点**。
