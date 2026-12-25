<div align="center">

# Antigravity Codex Duo

**A lightweight, zero-MCP Antigravity plugin pairing your Antigravity lead agent (Gemini, Claude, etc.) with OpenAI Codex CLI — with dual anti-contamination, bidirectional falsification-first review, and a zero-dependency local live workbench.**

[![Tests](https://github.com/Sh1njuuovo/antigravity-codex-duo/actions/workflows/test.yml/badge.svg)](https://github.com/Sh1njuuovo/antigravity-codex-duo/actions/workflows/test.yml)
[![Platform](https://img.shields.io/badge/Antigravity-Plugin-4285F4?logo=google&logoColor=white)](https://github.com/Sh1njuuovo/antigravity-codex-duo)
[![Runtime](https://img.shields.io/badge/Codex_CLI-Native_Exec-10A37F?logo=openai&logoColor=white)](https://github.com/openai/codex)
[![OS](https://img.shields.io/badge/OS-macOS%20%7C%20Linux-lightgrey)](#prerequisites)
[![Architecture](https://img.shields.io/badge/MCP-Zero_Overhead-orange)](#why-plugin-instead-of-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

**English** | [简体中文](./README.zh-CN.md)

</div>

---

<p align="center">
  <img src="./docs/assets/dashboard-timeline.png" alt="Antigravity Codex Duo live workbench — per-conversation isolation, token cache meter, and live timeline" width="100%" />
</p>

<details>
<summary>Preview: Dark mode PR-style Diff viewer &amp; Structured 5-field report card</summary>
<br />
<p align="center">
  <img src="./docs/assets/dashboard-diff-dark.png" alt="Dark mode per-file diff cards with dual line numbers in Antigravity Codex Duo" width="100%" />
</p>
<p align="center">
  <img src="./docs/assets/dashboard-output.png" alt="Structured 5-field output card in Antigravity Codex Duo dashboard" width="100%" />
</p>
</details>

---

## One-Sentence Install

Send this directly to **Antigravity** (App, IDE, or `agy` CLI) — zero extra daemons, zero third-party packages:

```text
Clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git to ~/.gemini/config/plugins/antigravity-codex-duo, run chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh, and execute it with --mode setup to verify my local Codex CLI and active default model.
```

*(Prefer manual CLI setup? See [Quick Start](#quick-start).)*

---

## Why Antigravity Codex Duo?

Pairing your **Antigravity lead agent** (Gemini, Claude, etc.) with **OpenAI Codex CLI** combines complementary strengths without dragging raw Codex verbosity into your main conversation:

| Role | Strengths | Common Failure Modes |
| :--- | :--- | :--- |
| **Antigravity Lead (Gemini / Claude / etc.)** | High-level architecture, requirement decomposition, frontend visual alignment & screenshot review, concise human communication, and minimalist code simplification. | Occasional factual hallucinations on low-level API signatures, parameter names, or subtle edge cases. |
| **Codex CLI (GPT)** | High-accuracy multi-file implementation, complex refactoring, iterative local debugging, and rigorous detail verification. | Verbose engineering jargon, unnecessary defensive branches (redundant `try/except`, speculative fallbacks), and unrequested verification clutter. |

A third, often overlooked issue is **in-context tone contagion**: piping raw, verbose Codex transcripts directly back into the lead model's main conversation bloats the context window and degrades the lead model's communication clarity.

### What You Get Out of the Box

* **Dual Anti-Contamination**: `exec` / `resume` locks Codex's final output to a minimal 5-field JSON schema (`--output-schema report.schema.json`), while full logs stay under `~/.cache/antigravity-codex-duo/runs/` and pass through an isolated lightweight (`flash`) subagent before entering your main chat.
* **Bidirectional Collaboration**: Lead handles planning, docs, visual alignment, and micro-edits; Codex handles substantive coding (`exec` / `resume`, optional `--worktree`) and read-only falsification-first audits (`review` + convergent `recheck`).
* **Native Antigravity Side Pane + Local Workbench (`127.0.0.1:8765`)**: Pure Python 3 stdlib + a zero-dependency Node sidecar (`sidecars/dashboard/`, **zero MCP**) so you can view runs either right inside Antigravity's native side pane (`Codex Duo`) or in a browser. Features **`Current Chat` / `Today` / `All`** segmented isolation (auto-locked to the active conversation in the side pane), light/dark theme toggle, tiered timeline, PR-style per-file diff cards with dual line numbers, structured output card, optional compact inline chat delivery cards (`<agent-embed>`), one-click history cleanup, and 7-day auto-retention.
* **API Relay & Model-Agnostic Friendly**: Never hardcodes model versions (inherits `~/.codex/config.toml`), works cleanly with both official accounts and third-party API relays (no 5h/7d official quota API required; tracks per-conversation and daily **Token & Prompt Cache Hit Rate** directly; includes `--no-schema` opt-out).

---

## Architecture

```mermaid
flowchart LR
    User["User"] <-->|"Concise human interaction"| Lead["Antigravity Lead<br/>Architect / UI Owner / Reviewer"]
    Lead -->|"1. Minimal task spec + guardrails"| Exec["Codex CLI (exec / resume)<br/>workspace-write + --output-schema"]
    Lead -->|"2. Falsification-first audit"| Review["Codex CLI (review)<br/>sandbox: read-only"]
    Exec -->|"Logs, diff & commands -> ~/.cache"| Translator["Isolated Subagent<br/>(Lightweight Flash Model)"]
    Review -->|"Logs & output -> ~/.cache"| Translator
    Translator -->|"Plain factual brief + bloat check<br/>(grounded in git diff HEAD)"| Lead
```

---

## Why Plugin Instead of MCP?

Instead of wrapping Codex in a multi-tool MCP server and persistent state database, this plugin invokes the official `codex` CLI directly via Antigravity's native progressive-disclosure Skill + 13-line always-on Rule:

| Dimension | Antigravity Plugin (Rule + Skill + `codex exec`) | Typical Third-Party Codex MCP Wrapper |
| :--- | :--- | :--- |
| **Context Token Cost** | Minimal (about 13-line always-on rule; full playbook loaded on demand). | Often injects multi-tool schemas and routing ceremony on every turn. |
| **Runtime Dependencies** | Zero third-party packages or MCP bridges; calls official `codex` directly. | Requires maintaining a separate Node/Python MCP bridge and state store. |
| **Output Isolation** | `--output-schema` + raw logs under `~/.cache/antigravity-codex-duo/runs/` + isolated subagent rewrite. | Tool responses commonly return raw text directly into the main context. |
| **Native Feature Parity** | Direct access to `exec`, `resume <SESSION_ID>`, `--output-schema`, `-s read-only`, `--approve-for-me`, and `--worktree`. | Dependent on third-party wrapper maintenance and host API stability. |

---

## Task Routing & Model/Effort Matrix

Users can always pick any Codex model and effort explicitly. When unspecified, the lead agent routes dynamically across four tiers without hardcoding model versions:

| Tier | Typical Scenarios | Recommended Model Role | Reasoning Effort | Workflow Mode |
| :--- | :--- | :--- | :--- | :--- |
| **L0: Lead Direct** | Papers/repo comprehension, architecture, docs, UI style alignment & screenshot review, few-line micro-edits | **Lead Agent directly** (avoids Codex cold-start cost) | — | Direct |
| **L1: Light Exec / Recheck** | Scoped bug fixes, unit tests, single-file substantive logic, follow-up `recheck` audits | Fast coding model (e.g., `sol` tier) or `config.toml` default | `low` / `medium` | `--mode exec` / `review` |
| **L2: Standard Build / Audit** | Frontend & backend feature implementation, multi-file refactors, first-pass hallucination audit | Active primary model in `config.toml` | `medium` / `high` | `--mode exec` / `review` |
| **L3: Heavy / Deep Debugging** | Large multi-module refactors, complex algorithms/concurrency bugs, high-risk design falsification | Latest flagship model | `high` / `xhigh` (or `max` if confirmed) | `--mode exec` (`--worktree`) / `review` |

---

## Measured Benchmarks & Showcases

All walkthroughs below were executed on `codex-cli 0.163.0` (`gpt-6.1-sol`, `effort=medium`) and are documented in [`examples/`](./examples/):

| Case | Scenario | Measured Result | Full Record |
| :--- | :--- | :--- | :--- |
| **Case 1 (A/B)** | Add `search` & `delete` + unit tests to a Python `TaskStore` | Primary chat context reduced from **186 lines (7.2 KB)** to **18 lines (about 0.7 KB)** (**about 90.3% smaller**); clean `+51` line diff, 0 defensive bloat, 6/6 tests passed (30 s Codex + about 15 s translation) | [01-ab-feature-build.md](./examples/01-ab-feature-build.md) |
| **Case 2 (Worktree + Resume)** | Fix boundary bugs in a dirty repo (`--worktree`), then add `remaining()` in the same session (`--session`) | **252 lines (10.4 KB)** of raw logs kept out of main chat; dirty `main` workspace untouched; surgical `+18 / -2` diff verified across 2 turns (26 s + 49 s) | [02-worktree-bugfix-resume.md](./examples/02-worktree-bugfix-resume.md) |
| **Case 3 (Dogfood Audit)** | Read-only Codex audit of this plugin itself (`d392539` → `1c44abf`) | Caught a real breaking CLI hallucination (`resume --color never`) and `--worktree` diff blind spot while rejecting over-engineered scope creep | [03-dogfood-hallucination-audit.md](./examples/03-dogfood-hallucination-audit.md) |

---

## Quick Start

### Prerequisites

* **OS**: macOS or Linux (Bash + Python 3 stdlib for the optional local dashboard).
* [Google Antigravity](https://antigravity.google) with global plugin support.
* [OpenAI Codex CLI](https://github.com/openai/codex) installed and configured (official OpenAI account or custom API relay in `~/.codex/config.toml`).

### Manual CLI Install

1. Clone into your global Antigravity plugins directory and make the script executable:

```bash
git clone https://github.com/Sh1njuuovo/antigravity-codex-duo.git ~/.gemini/config/plugins/antigravity-codex-duo
chmod +x ~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh
```

*(If using the `agy` CLI, you can also run `agy plugin install ./antigravity-codex-duo`.)*

2. Run the zero-token environment check:

```bash
~/.gemini/config/plugins/antigravity-codex-duo/skills/antigravity-codex-duo/scripts/run_codex.sh --mode setup
```

3. Verify `antigravity-codex-duo` is enabled in Antigravity's **Customizations** panel. All future conversations activate it automatically.

---

## Direct Script Interface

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
* `--title`: Optional short task title displayed in the dashboard sidebar (auto-extracted and trimmed from the prompt if omitted).
* `--worktree`: Run `exec` inside an isolated managed Git worktree (the actual path is returned as `EXEC_DIR`).
* `--out`: Optional output file path for Codex's final message.
* `--no-schema` / `CODEX_DUO_NO_SCHEMA=1`: Disable the default 5-field `--output-schema` constraint on `exec` / `resume` (useful if a custom API relay does not support Structured Outputs).
* `--no-ui` / `CODEX_DUO_NO_UI=1`: Disable auto-starting the local dashboard.
* `CODEX_DUO_PORT`: Local dashboard port (default `8765`, bound strictly to `127.0.0.1`).
* `CODEX_DUO_RETENTION_DAYS`: Auto-prune non-running run directories older than N days (default `7`; set `0` to disable).
* `CODEX_BIN`: Optional override for the `codex` binary path (defaults to `codex` on `PATH`).

---

## FAQ

* **Does it work with third-party Codex API relays (no ChatGPT 5h/7d quota)?**
  Yes. It reads your existing `~/.codex/config.toml` directly, never queries official ChatGPT quota APIs, and tracks per-conversation / daily Token & prompt cache hit rate straight from official `codex exec --json` events.
* **What if my API relay or older `codex` binary rejects `--output-schema`?**
  Pass `--no-schema` or set `export CODEX_DUO_NO_SCHEMA=1` to disable structured output constraints cleanly.
* **Can I use Claude or another model as the Antigravity lead agent?**
  Yes. The plugin is completely decoupled from the lead model — it works with Gemini, Claude, or any model running in Antigravity.
* **Why does Antigravity prompt for permission the first time `run_codex.sh` runs?**
  `codex` needs network access and `~/.codex` config outside the workspace sandbox. Approve the script when prompted; never bypass safety checks.
* **How do I update, test, or uninstall?**
  * Update: `git -C ~/.gemini/config/plugins/antigravity-codex-duo pull`
  * Offline tests: `python3 -m unittest discover -s ~/.gemini/config/plugins/antigravity-codex-duo/tests -v`
  * Uninstall: remove `~/.gemini/config/plugins/antigravity-codex-duo` (and optionally `~/.cache/antigravity-codex-duo`).

---

## Repository Layout

```text
antigravity-codex-duo/
├── .github/workflows/test.yml                     # CI: bash/node syntax + stdlib unittest
├── plugin.json                                    # Antigravity plugin manifest
├── README.md                                      # Documentation (English)
├── README.zh-CN.md                                # Documentation (Simplified Chinese)
├── LICENSE                                        # MIT License
├── docs/assets/                                   # Dashboard showcase screenshots
├── examples/                                      # Real-world benchmark & walkthrough records
├── tests/
│   └── test_duo.py                                # Zero-dependency offline unittest suite
├── rules/
│   └── AGENTS.md                                  # Lightweight always-on routing & quality rules
├── sidecars/
│   └── dashboard/
│       ├── sidecar.json                           # Zero-MCP Antigravity native side-pane manifest
│       └── main.mjs                               # Thin Node sidecar proxy (reuses dashboard.py)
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

* **Local Orchestration, Zero External Proxies**: All scripts run locally using your existing Antigravity and Codex CLI credentials; model inference connects directly to your configured providers.
* **Zero Telemetry & Localhost-Only UI**: No external analytics, CDN assets, or third-party servers; the local workbench binds strictly to `127.0.0.1`.
* **Explicit Sandboxing**: Implementation runs under Codex's `workspace-write` sandbox (`--approve-for-me`), and audits strictly enforce `read-only` access.

---

## License

Distributed under the [MIT License](./LICENSE).
