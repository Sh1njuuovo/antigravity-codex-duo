<div align="center">

# Codex Commander

**A lightweight, zero-MCP Antigravity plugin for orchestrating Gemini Neon and OpenAI Codex CLI (GPT) in a bidirectional, context-isolated workflow.**

[![Platform](https://img.shields.io/badge/Antigravity-Plugin-4285F4?logo=google&logoColor=white)](https://github.com/Sh1njuuovo/codex-commander)
[![Runtime](https://img.shields.io/badge/Codex_CLI-Native_Exec-10A37F?logo=openai&logoColor=white)](https://github.com/openai/codex)
[![Architecture](https://img.shields.io/badge/MCP-Zero_Overhead-orange)](#why-plugin-instead-of-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

**English** | [简体中文](./README.zh-CN.md)

</div>

---

## Overview

**Codex Commander** pairs **Gemini Neon** (as lead architect, communicator, and reviewer) with **OpenAI Codex CLI** (as execution worker and fact-checker) into a single persistent Antigravity plugin.

Instead of wrapping Codex in a heavy multi-agent framework or a persistent MCP server, Codex Commander relies on Antigravity's native **progressive-disclosure Skills**, a minimal always-on **Rule**, and a thin shell wrapper around `codex exec`.

### Problem Statement

In day-to-day software engineering, frontier models exhibit asymmetric strengths and failure modes:

| Role | Strengths | Common Failure Modes |
| :--- | :--- | :--- |
| **Gemini Neon** | High-level architecture, requirement decomposition, concise human communication, and minimalist code simplification. | Occasional factual hallucinations on low-level API signatures, parameter names, or subtle edge cases. |
| **Codex CLI (GPT)** | High-accuracy multi-file implementation, complex refactoring, iterative local debugging, and rigorous detail verification. | Verbose engineering jargon, unnecessary defensive programming (redundant `try/except`, speculative fallbacks), and unrequested verification artifacts (smoke tests, probes, SHA-256 manifests). |

A third, often overlooked issue is **in-context tone contagion**: piping raw, verbose Codex transcripts directly back into the lead model's main conversation rapidly bloats the context window and degrades the lead model's communication clarity.

Codex Commander addresses all three problems through **bidirectional delegation**, **isolated output translation**, and **diff-first quality gates**.

---

## Architecture

```mermaid
flowchart LR
    User["User"] <-->|"Concise human interaction"| Gemini["Gemini Neon<br/>Architect / Orchestrator / Reviewer"]
    Gemini -->|"1. Minimal task spec + guardrails"| Exec["Codex CLI (exec / resume)<br/>sandbox: workspace-write"]
    Gemini -->|"2. Hallucination audit"| Review["Codex CLI (review)<br/>sandbox: read-only"]
    Exec -->|"Raw logs & output -> /tmp"| Translator["Isolated Subagent<br/>(Lightweight Flash Model)"]
    Review -->|"Raw logs & output -> /tmp"| Translator
    Translator -->|"Factual summary + bloat alert<br/>(grounded in git diff)"| Gemini
```

### Core Mechanisms

1. **Bidirectional Collaboration**
   * **Forward Execution (`exec` / `resume`)**: Gemini designs the architecture and dispatches a bounded task specification. Codex implements changes in a `workspace-write` sandbox (with optional `--worktree` isolation and `resume --last` for follow-up iterations).
   * **Reverse Hallucination Audit (`review`)**: After Gemini drafts a critical design or edits core logic, Codex runs in a `read-only` sandbox to verify API existence, type consistency, and edge-case correctness against the actual codebase.
2. **Context Isolation (Preventing Tone Contagion)**
   * `run_codex.sh` redirects all verbose Codex stdout/stderr logs and final responses to temporary files under `/tmp`, returning only four lines of structured metadata to the primary conversation.
   * A dedicated lightweight subagent (`flash`) reads the raw output alongside `git status` and `git diff`, strips bureaucratic phrasing and over-engineered suggestions, and returns a concise factual brief plus a bloat alert if defensive clutter was introduced.
3. **Diff-First Quality Gate**
   * Gemini never trusts self-reported execution summaries at face value. Before reporting back to the user, it audits the actual `git diff`, removes unrequested defensive branches or ceremonial validation scripts (or rejects them via `resume`), and delivers a clean summary.
4. **User-Controlled Reasoning Effort**
   * Task complexity maps explicitly to Codex reasoning effort (`medium`, `high`, `xhigh`). When no tier has been specified in the active session, Gemini confirms the target tier with the user before dispatching work.

---

## Why Plugin Instead of MCP?

| Dimension | Antigravity Plugin (Rule + Skill + `codex exec`) | Third-Party Codex MCP Server |
| :--- | :--- | :--- |
| **Context Token Cost** | Minimal (~15-line always-on rule; full playbook loaded on demand). | Permanent tool schema injected into every conversation turn. |
| **Runtime Dependencies** | Zero extra daemons or wrappers; invokes the official `codex` binary directly. | Requires maintaining and debugging a separate Node/Python MCP bridge. |
| **Session & Isolation** | Native `codex exec resume --last`, `-s workspace-write`, `-s read-only`, and `--worktree`. | Dependent on third-party wrapper maintenance and feature parity. |
| **Output Isolation** | Raw logs stay in `/tmp`; translated via an isolated subagent before entering main context. | Tool responses typically return raw text directly into the main context. |

---

## Task Routing & Effort Matrix

| Task Type | Primary Model | Suggested Codex Effort | Workflow Mode |
| :--- | :--- | :--- | :--- |
| Literature reading, note-taking, architecture design, documentation, 1–2 file edits | **Gemini Neon** | N/A (handled directly) | Direct |
| Multi-file feature implementation, moderate bug fixes | **Codex CLI** (led by Gemini) | `medium` / `high` | `--mode exec` |
| Large-scale refactoring, complex algorithms, deep debugging | **Codex CLI** (led by Gemini) | `xhigh` | `--mode exec` (`--worktree`) |
| Fact-checking Gemini's plans or critical code for hallucinations | **Codex CLI** (read-only) | `high` / `xhigh` | `--mode review` |

---

## Quick Start

### Prerequisites

* [Google Antigravity](https://antigravity.google) with global plugin support.
* [OpenAI Codex CLI](https://github.com/openai/codex) installed and authenticated (`codex --version` succeeds).

### Installation

1. Clone this repository into your global Antigravity plugins directory:

```bash
git clone https://github.com/Sh1njuuovo/codex-commander.git ~/.gemini/config/plugins/codex-commander
chmod +x ~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh
```

2. Verify that `codex-commander` appears as enabled in Antigravity's **Customizations** panel. No manual prompt injection is needed in future conversations.

3. *(Optional)* Reinforce minimalist code generation on the Codex side by appending the following rule to `~/.codex/AGENTS.md`:

```markdown
Follow minimal necessary implementation: avoid defensive over-engineering, redundant try/except blocks, speculative fallbacks, or compatibility branches for controlled inputs. Unless explicitly requested, do not create smoke tests, probe scripts, SHA-256 checksums, or manifest audit scripts.
```

---

## Usage Examples

Once installed, start any Antigravity conversation and describe your task naturally:

* **Standard Implementation**
  > Align with me on the design first, then delegate implementation to Codex (`high`) and review the diff before reporting back.
* **Large-Scale Refactoring**
  > This is a major refactor across multiple modules. Use Codex (`xhigh`) in a worktree and strip out any unnecessary defensive code.
* **Reverse Hallucination Audit**
  > Run a read-only Codex (`high`) review on the plan we just drafted to check for API hallucinations or edge-case bugs.

### Direct Script Interface

`run_codex.sh` can also be invoked standalone for testing or automation:

```bash
~/.gemini/config/plugins/codex-commander/skills/codex-commander/scripts/run_codex.sh \
  --mode exec \
  --model "${CODEX_MODEL:-gpt-6.1-sol}" \
  --effort high \
  --cd /path/to/repo \
  --prompt-file /tmp/task.md
```

Supported flags:
* `--mode`: `exec` (default), `review` (read-only), or `resume` (continues the latest session in `--cd`).
* `--model`: Target Codex model (defaults to `$CODEX_MODEL` or `gpt-6.1-sol`).
* `--effort`: Reasoning effort (`low`, `medium`, `high`, `xhigh`).
* `--cd`: Target workspace directory.
* `--worktree`: Run `exec` inside an isolated managed Git worktree.
* `--out`: Optional output file path for Codex's final message.

---

## Repository Layout

```text
codex-commander/
├── plugin.json                               # Antigravity plugin manifest
├── README.md                                 # Documentation (English)
├── README.zh-CN.md                           # Documentation (Simplified Chinese)
├── LICENSE                                   # MIT License
├── rules/
│   └── AGENTS.md                             # Lightweight always-on routing & quality rules
└── skills/
    └── codex-commander/
        ├── SKILL.md                          # On-demand orchestration playbook
        └── scripts/
            └── run_codex.sh                  # Non-interactive codex exec/review/resume wrapper
```

---

## Security & Privacy

* **100% Local Execution**: This plugin runs exclusively on your local machine using your existing Antigravity and Codex CLI credentials.
* **Zero Telemetry**: No external servers, proxies, or analytics are bundled.
* **Explicit Sandboxing**: Implementation runs under Codex's `workspace-write` sandbox (`--approve-for-me`), and audits strictly enforce `read-only` access.

---

## License

Distributed under the [MIT License](./LICENSE).
