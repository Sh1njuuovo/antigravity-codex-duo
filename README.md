<div align="center">

# Antigravity Codex Duo

**A lightweight, zero-MCP Antigravity plugin pairing your Antigravity lead agent (Gemini, Claude, etc.) with OpenAI Codex CLI in a bidirectional, context-isolated workflow.**

[![Platform](https://img.shields.io/badge/Antigravity-Plugin-4285F4?logo=google&logoColor=white)](https://github.com/Sh1njuuovo/antigravity-codex-duo)
[![Runtime](https://img.shields.io/badge/Codex_CLI-Native_Exec-10A37F?logo=openai&logoColor=white)](https://github.com/openai/codex)
[![OS](https://img.shields.io/badge/OS-macOS%20%7C%20Linux-lightgrey)](#prerequisites)
[![Architecture](https://img.shields.io/badge/MCP-Zero_Overhead-orange)](#why-plugin-instead-of-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

**English** | [简体中文](./README.zh-CN.md)

</div>

---

## Overview

**Antigravity Codex Duo** pairs your **Antigravity lead agent** (e.g., Gemini, Claude — acting as architect, UI/visual owner, communicator, and reviewer) with **OpenAI Codex CLI** (as execution worker and fact-checker) into a single persistent Antigravity plugin.

Instead of wrapping Codex in a heavy multi-agent framework or a persistent MCP server, it relies on Antigravity's native **progressive-disclosure Skills**, a minimal always-on **Rule**, and a thin Bash wrapper around `codex exec`.

### Problem Statement

In our day-to-day software engineering practice, pairing these two models reveals complementary strengths and recurring trade-offs (which vary by model version and prompt):

| Role | Strengths | Common Failure Modes |
| :--- | :--- | :--- |
| **Gemini Neon** | High-level architecture, requirement decomposition, frontend/visual design, concise human communication, and minimalist code simplification. | Occasional factual hallucinations on low-level API signatures, parameter names, or subtle edge cases. |
| **Codex CLI (GPT)** | High-accuracy multi-file implementation, complex refactoring, iterative local debugging, and rigorous detail verification. | Verbose engineering jargon, unnecessary defensive programming (redundant `try/except`, speculative fallbacks), and unrequested verification artifacts (smoke tests, probes, SHA-256 manifests). |

A third, often overlooked issue is **in-context tone contagion**: piping raw, verbose Codex transcripts directly back into the lead model's main conversation rapidly bloats the context window and degrades the lead model's communication clarity.

Antigravity Codex Duo addresses all three problems through **bidirectional delegation**, **isolated output translation**, and **diff-first quality gates**.

---

## Architecture

```mermaid
flowchart LR
    User["User"] <-->|"Concise human interaction"| Gemini["Gemini Neon<br/>Architect / UI Owner / Reviewer"]
    Gemini -->|"1. Minimal task spec + guardrails"| Exec["Codex CLI (exec / resume)<br/>sandbox: workspace-write"]
    Gemini -->|"2. Hallucination audit"| Review["Codex CLI (review)<br/>sandbox: read-only"]
    Exec -->|"Raw logs & output -> ~/.cache"| Translator["Isolated Subagent<br/>(Lightweight Flash Model)"]
    Review -->|"Raw logs & output -> ~/.cache"| Translator
    Translator -->|"Factual summary + bloat alert<br/>(grounded in git diff HEAD)"| Gemini
```

### Core Mechanisms

1. **Bidirectional Collaboration & Clear Ownership (Lead Plans & Reviews, Codex Builds)**
   * **Lead Agent Owns Alignment, Docs & Micro-Edits**: Requirements, large-codebase/paper comprehension, architecture, documentation, pre-build visual alignment & high-res screenshot inspection (never feeding multi-MB images into Codex history), plus trivial few-line edits that do not justify a Codex cold start.
   * **Forward Execution (`exec` / `resume`)**: All substantive coding (both backend and frontend once visual direction is aligned), bug fixes, tests, and refactors are dispatched to Codex via a bounded task spec (goals, external contracts, non-goals, and acceptance command—without micromanaging internal pseudocode, plus a 2-strike stop rule). Codex executes in a `workspace-write` sandbox (`--approve-for-me`, optional `--worktree`).
   * **Reverse Hallucination Audit (`review` — Falsification-First & Convergent)**: After the lead agent drafts a critical design or edits core logic, Codex runs in a `read-only` sandbox instructed to actively construct counterexamples and surface API hallucinations or boundary bugs. Follow-up re-checks (`recheck`) strictly verify closed findings and direct regressions to prevent endless unrelated nitpicking.
2. **Context Isolation (Preventing Tone Contagion)**
   * `run_codex.sh` redirects verbose Codex stdout/stderr logs and final responses to run directories under `~/.cache/antigravity-codex-duo/runs/`, returning only compact metadata (`RUN_ID`, `DASHBOARD_URL`, `STATUS`, `MODE/MODEL/EFFORT`, `EXEC_DIR`, `SESSION_ID`, and file paths) to the primary conversation.
   * A dedicated lightweight subagent (`flash`) reads the raw output alongside `git status --short` and `git diff HEAD` (plus newly created files) inside `EXEC_DIR`, cross-checks verification output in `LOG_FILE`, and returns a concise factual brief plus a bloat alert if unnecessary defensive clutter was introduced.
3. **Diff-First Quality Gate & Session Hygiene**
   * The lead agent inspects key modified files and flagged diff sections directly before reporting back, removing unrequested defensive branches or ceremonial validation scripts (or rejecting them via `--mode resume --session <SESSION_ID>`), and re-runs verification if it edits code directly.
   * Follow-up fixes within the same task use `--mode resume --session <SESSION_ID>`; across major phase transitions or overnight breaks after a verified stage, the lead agent writes a compact handoff and starts a fresh `--mode exec` session to avoid cold-cache context bloat.
4. **Model-Agnostic Dynamic Routing (Zero Hardcoded Models)**
   * `run_codex.sh` never hardcodes a model version: omitting `--model` / `--effort` automatically inherits your active `~/.codex/config.toml` defaults (e.g., `gpt-6.3-astra`, `gpt-6.2-sol`, or any future release). Users can override explicitly per turn, or let the lead agent recommend a tier using the L0–L3 routing matrix below.
5. **Real-Time Local Live Dashboard (Zero Black Box, Zero Token Cost)**
   * Powered by official `codex exec --json` event streams and a zero-dependency Python 3 stdlib server (`dashboard.py`) bound strictly to `127.0.0.1:8765`.
   * Automatically starts when a task is dispatched and prints a clickable `DASHBOARD_URL` so you can watch the task spec, live commands & exit codes, edited files, token/cache stats, and live `git diff` in a clean light-mode workbench—without leaking a single raw line into the primary chat.

---

## Why Plugin Instead of MCP?

While exact behavior depends on the host and MCP wrapper implementation, this plugin avoids running a separate Codex MCP server for practical simplicity:

| Dimension | Antigravity Plugin (Rule + Skill + `codex exec`) | Typical Third-Party Codex MCP Wrapper |
| :--- | :--- | :--- |
| **Context Token Cost** | Minimal (~15-line always-on rule; full playbook loaded on demand). | Often injects tool schemas on every turn unless deferred by the host. |
| **Runtime Dependencies** | Zero extra daemons or wrappers; invokes the official `codex` binary directly. | Requires maintaining and debugging a separate Node/Python MCP bridge. |
| **Session & Isolation** | Direct access to official `codex exec`, `resume <SESSION_ID>`, `-s read-only`, `--approve-for-me`, and `--worktree`. | Dependent on third-party wrapper maintenance and feature parity. |
| **Output Isolation** | Raw logs stay under `~/.cache/antigravity-codex-duo/runs/`; translated via an isolated subagent before entering main context. | Tool responses commonly return raw text directly into the main context. |

---

## Task Routing & Model/Effort Matrix

Users can always pick any Codex model and effort explicitly. When unspecified, the lead agent routes dynamically across four tiers without hardcoding model versions:

| Tier | Typical Scenarios | Recommended Model Role | Reasoning Effort | Workflow Mode |
| :--- | :--- | :--- | :--- | :--- |
| **L0: Lead Direct** | Papers/repo comprehension, architecture, docs, UI style alignment & screenshot review, few-line micro-edits | **Lead Agent directly** (avoids Codex cold-start cost) | — | Direct |
| **L1: Light Exec / Recheck** | Scoped bug fixes, unit tests, single-file substantive logic, follow-up `recheck` audits | Fast coding model (e.g., `sol` tier) or `config.toml` default | `low` / `medium` | `--mode exec` / `review` |
| **L2: Standard Build / Audit** | Frontend & backend feature implementation, multi-file refactors, first-pass hallucination audit | Active primary model in `config.toml` (e.g., `gpt-6.3-astra` / `gpt-6.2-sol`) | `medium` / `high` | `--mode exec` / `review` |
| **L3: Heavy / Deep Debugging** | Large multi-module refactors, complex algorithms/concurrency bugs, high-risk design falsification | Latest flagship model (e.g., `gpt-6.3-astra`) | `high` / `xhigh` (or `max` if confirmed) | `--mode exec` (`--worktree`) / `review` |

---

## Measured Benchmarks & Showcases

All walkthroughs below were executed on `codex-cli 0.163.0` (`gpt-6.1-sol`, `effort=medium`) and are documented in [`examples/`](./examples/):

| Case | Scenario | Measured Result | Full Record |
| :--- | :--- | :--- | :--- |
| **Case 1 (A/B)** | Add `search` & `delete` + unit tests to a Python `TaskStore` | Primary chat context reduced from **186 lines (7.2 KB)** to **18 lines (~0.7 KB)** (**~90.3% smaller**); clean `+51` line diff, 0 defensive bloat, 6/6 tests passed (30 s Codex + ~15 s translation) | [01-ab-feature-build.md](./examples/01-ab-feature-build.md) |
| **Case 2 (Worktree + Resume)** | Fix boundary bugs in a dirty repo (`--worktree`), then add `remaining()` in the same session (`--session`) | **252 lines (10.4 KB)** of raw logs kept in `/tmp`; dirty `main` workspace untouched; surgical `+18 / -2` diff verified across 2 turns (26 s + 49 s) | [02-worktree-bugfix-resume.md](./examples/02-worktree-bugfix-resume.md) |
| **Case 3 (Dogfood Audit)** | Read-only Codex audit of this plugin itself (`d392539` → `1c44abf`) | Caught a real breaking CLI hallucination (`resume --color never`) and `--worktree` diff blind spot while rejecting over-engineered scope creep | [03-dogfood-hallucination-audit.md](./examples/03-dogfood-hallucination-audit.md) |

---

## Quick Start

### Prerequisites

* **OS**: macOS or Linux (Bash).
* [Google Antigravity](https://antigravity.google) with global plugin support.
* [OpenAI Codex CLI](https://github.com/openai/codex) installed and authenticated (verified on `codex-cli 0.163.0` across `setup`, `exec`, `review`, and `resume`).

### Installation

#### Option 1: One-Sentence Prompt Install (Recommended)

Send the following prompt directly to **Antigravity** (App, IDE, or `agy` CLI):

```text
Clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git to ~/.gemini/config/plugins/antigravity-codex-duo, run chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh, and execute it with --mode setup to verify my local Codex CLI and active default model.
```

#### Option 2: Manual CLI Install

1. Clone this repository into your global Antigravity plugins directory (or clone elsewhere and symlink via `ln -s` so `git pull` updates in place):

```bash
git clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git ~/.gemini/config/plugins/antigravity-codex-duo
chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh
```

*(If using the `agy` CLI, you can also install via `agy plugin install ./antigravity-codex-duo`.)*

2. Run the zero-token environment check:

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

3. Verify that `antigravity-codex-duo` appears as enabled in Antigravity's **Customizations** panel. No manual prompt injection is needed in future conversations.

4. *(Optional)* Reinforce minimalist code generation on the Codex side by appending the following rule to `~/.codex/AGENTS.md`:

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
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh \
  --mode exec \
  --effort high \
  --cd /path/to/repo \
  --prompt-file /tmp/task.md
```

Supported flags & environment variables:
* `--mode`: `setup` (zero-token check), `ui` (start/show local live dashboard), `exec` (default), `review` (read-only), or `resume` (continues a previous session).
* `--session`: Target Codex session ID for `--mode resume` (returned as `SESSION_ID` by the previous run; falls back to `--last` if omitted).
* `--conversation`: Optional conversation ID for dashboard per-conversation filtering (defaults to `$CODEX_DUO_CONVERSATION_ID`, or auto-detected from Antigravity's environment).
* `--model`: Optional Codex model slug override (defaults to `$CODEX_MODEL`, or inherits `~/.codex/config.toml` when unset).
* `--effort`: Optional reasoning effort override (`low`, `medium`, `high`, `xhigh`, `max`, `ultra`; defaults to `$CODEX_EFFORT`, or inherits `~/.codex/config.toml` when unset).
* `--cd`: Target workspace directory.
* `--worktree`: Run `exec` inside an isolated managed Git worktree (the actual path is returned as `EXEC_DIR`).
* `--out`: Optional output file path for Codex's final message.
* `--no-schema` / `CODEX_DUO_NO_SCHEMA=1`: Disable the default 5-field `--output-schema` constraint on `exec` / `resume` (useful if a custom API relay does not support Structured Outputs).
* `--no-ui` / `CODEX_DUO_NO_UI=1`: Disable auto-starting the local dashboard.
* `CODEX_DUO_PORT`: Local dashboard port (default `8765`, bound strictly to `127.0.0.1`).
* `CODEX_DUO_RETENTION_DAYS`: Auto-prune non-running run directories older than N days (default `7`; set `0` to disable).
* `CODEX_BIN`: Optional override for the `codex` binary path (defaults to `codex` on `PATH`).

---

## Repository Layout

```text
antigravity-codex-duo/
├── plugin.json                                    # Antigravity plugin manifest
├── README.md                                      # Documentation (English)
├── README.zh-CN.md                                # Documentation (Simplified Chinese)
├── LICENSE                                        # MIT License
├── examples/                                      # Real-world benchmark & walkthrough records
├── tests/
│   └── test_duo.py                                # Zero-dependency offline unittest suite
├── rules/
│   └── AGENTS.md                                  # Lightweight always-on routing & quality rules
└── skills/
    └── antigravity-codex-duo/
        ├── SKILL.md                               # On-demand orchestration playbook
        └── scripts/
            ├── run_codex.sh                       # Non-interactive setup/ui/exec/review/resume wrapper
            ├── report.schema.json                 # Minimal 5-field --output-schema for exec/resume
            └── dashboard.py                       # Zero-dependency local live workbench (127.0.0.1)
```

---

## Security & Privacy

* **Local Orchestration, Zero External Proxies**: All orchestration scripts run locally using your existing Antigravity and Codex CLI credentials; model inference still connects directly to your configured cloud providers.
* **Zero Telemetry**: No third-party backend servers, proxies, or analytics are bundled.
* **Explicit Sandboxing**: Implementation runs under Codex's `workspace-write` sandbox (`--approve-for-me`), and audits strictly enforce `read-only` access.

---

## License

Distributed under the [MIT License](./LICENSE).
