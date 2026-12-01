---
name: codex-commander
description: >-
  Orchestrate the local Codex CLI (GPT) from Gemini Neon for heavy multi-file coding,
  refactoring, hard debugging, or read-only hallucination audits of Gemini's plans and code.
  Use whenever delegating implementation to Codex, resuming a Codex session, or running a
  Codex fact-check/review while keeping Codex's raw output isolated from the main chat.
---

# Codex Commander Playbook

通过本机 `codex exec` 调度 GPT 完成硬核编码与反向幻觉核查，同时隔离 Codex 原始输出，防止黑话和过度工程污染主对话。

脚本路径：
`~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh`

## 第一步：确认模型与推理档位

如果当前对话里用户尚未指定 Codex 档位，先用一句话向用户确认：
- 默认模型：`gpt-6.1-sol`
- 推理档位：小型/常规任务建议 `medium` 或 `high`，大型/高难任务建议 `xhigh`

用户确认后，本对话内直接沿用，不再重复询问。

## 第二步：选择执行模式并写任务书

把任务书写入临时文件（例如 `/tmp/codex-task.md`），内容保持极简、无废话。脚本会自动在任务书前注入**反过度工程红线**，任务书本身只需写清以下 4 项：

```markdown
## 目标
（用 1-3 句直白的话说清要实现或核查什么）

## 允许涉及的范围
（列出具体文件或目录，不写泛泛的“整个仓库”）

## 约束与禁止项
（只列本次任务特有的业务约束；不要重复通用红线）

## 唯一验证方式
（给出 1-2 条最直接的验证命令，例如 pytest tests/test_foo.py；若只需改代码不跑命令则写“无需运行额外脚本”）
```

### 模式 A：正向执行（写代码 / 重构 / 修 Bug）

```bash
~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh \
  --mode exec \
  --model gpt-6.1-sol \
  --effort high \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-task.md
```

- 大范围高风险重构可追加 `--worktree`，在独立 Git worktree 中执行。
- 需要打回修改或接着改时，用 `--mode resume` 续接最近一次会话：

```bash
~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh \
  --mode resume \
  --model gpt-6.1-sol \
  --effort high \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-fix.md
```

### 模式 B：反向审阅（用 Codex 抓 Gemini 的幻觉）

当 Gemini 刚出了关键技术方案、或直接改了核心代码，需要核查是否存在虚构 API、参数错配、边界漏判或逻辑漏洞时：

```bash
~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh \
  --mode review \
  --model gpt-6.1-sol \
  --effort high \
  --cd /path/to/workspace \
  --prompt-file /tmp/codex-review.md
```

- `--mode review` 强制使用 `-s read-only` 沙箱，绝不修改工作区文件。
- 注意：`codex` 需要访问网络和 `~/.codex` 配置，若沙箱拦截，直接以 `BypassSandbox: true` 运行脚本。

## 第三步：独立小窗口翻译（严禁直接读原始长输出）

`run_codex.sh` 结束后，只会向主对话打印 4 行元信息（`STATUS`、`OUTPUT_FILE`、`LOG_FILE` 等）。

**严禁在主对话直接 `cat` 整份 `OUTPUT_FILE` 或 `LOG_FILE`**，以免 GPT 的官僚黑话污染主对话上下文。

立即调用 `invoke_subagent` 启动一个独立轻量窗口进行脱水翻译：
- `TypeName`: `"research"`
- `Model`: `"flash"`
- `Role`: `"Codex Output Translator"`
- `Prompt`（按模式二选一）：

**模式 A（编码结果翻译）**：
> 读取 `<OUTPUT_FILE>`（如执行失败则同时检查 `<LOG_FILE>` 末尾报错），并在 `<WORKDIR>` 执行 `git status --short` 和 `git diff`。请用最直白的人话，严格按以下 4 项输出不超过 15 行的摘要，过滤掉所有官僚黑话和客套：
> 1. 实际改动文件（以 git diff 为准）
> 2. 核心逻辑改动（不超过 5 条纯事实）
> 3. 验证命令及真实结果
> 4. 私货警报：检查 diff 里有没有出现多余的 try/except、无意义 fallback、冒烟测试、探针、SHA-256 校验、manifest 或未要求的新文件；如果有，直接点名文件和行号。

**模式 B（反向审阅结果翻译）**：
> 读取 `<OUTPUT_FILE>`。把 Codex 的审阅意见翻译成纯事实人话清单：
> 1. 只保留**真实存在的幻觉、API/字段错配、类型错误、明确 Bug 或逻辑矛盾**（附文件路径和行号）。
> 2. **直接丢弃**所有“建议补充冒烟测试/探针/哈希校验/防御性兜底/日志可观测性”类的过度工程建议。
> 3. 如果没有真问题，直接回复“未发现实质问题”。

## 第四步：Gemini 质检裁剪与汇报

1. 根据小窗口回传的摘要：
   - 若有**私货警报**（多余防御代码或仪式感校验），由 Gemini 直接精简删除，或写几句精简指令用 `--mode resume` 打回让 Codex 删干净。
   - 若是反向审阅发现了真实幻觉/Bug，由 Gemini 修正方案或代码。
2. 确认干净可用后，用简洁人话向用户汇报：**改了什么、验证结果、还有没有需要注意的点**。
