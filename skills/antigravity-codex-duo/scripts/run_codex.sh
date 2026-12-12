#!/usr/bin/env bash
set -euo pipefail

CODEX_BIN="${CODEX_BIN:-codex}"
MODE="exec"
MODEL="${CODEX_MODEL:-}"
EFFORT="${CODEX_EFFORT:-}"
WORKDIR="$(pwd)"
PROMPT_FILE=""
OUT_FILE=""
SESSION_ID=""
USE_WORKTREE="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --effort) EFFORT="$2"; shift 2 ;;
    --cd) WORKDIR="$2"; shift 2 ;;
    --prompt-file) PROMPT_FILE="$2"; shift 2 ;;
    --out) OUT_FILE="$2"; shift 2 ;;
    --session) SESSION_ID="$2"; shift 2 ;;
    --worktree) USE_WORKTREE="true"; shift 1 ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "$MODE" == "setup" ]]; then
  RESOLVED_BIN="$(command -v "$CODEX_BIN" || true)"
  if [[ -z "$RESOLVED_BIN" ]]; then
    echo "STATUS=missing"
    echo "ERROR=codex binary not found (checked CODEX_BIN='${CODEX_BIN}')"
    exit 1
  fi
  if ! VERSION_OUT="$("$RESOLVED_BIN" --version 2>&1)"; then
    echo "STATUS=failed"
    echo "CODEX_BIN=${RESOLVED_BIN}"
    echo "ERROR=codex --version failed"
    exit 1
  fi
  VERSION="$(printf '%s\n' "$VERSION_OUT" | tail -n 1)"
  CONFIG_FILE="${CODEX_HOME:-$HOME/.codex}/config.toml"
  CFG_MODEL=""
  CFG_EFFORT=""
  if [[ -f "$CONFIG_FILE" ]]; then
    CFG_MODEL="$(awk -F'"' '/^[[:space:]]*model[[:space:]]*=/ {print $2; exit}' "$CONFIG_FILE" || true)"
    CFG_EFFORT="$(awk -F'"' '/^[[:space:]]*model_reasoning_effort[[:space:]]*=/ {print $2; exit}' "$CONFIG_FILE" || true)"
  fi
  echo "STATUS=ok"
  echo "CODEX_BIN=${RESOLVED_BIN}"
  echo "CODEX_VERSION=${VERSION}"
  echo "ACTIVE_MODEL=${MODEL:-${CFG_MODEL:-<codex-default>}} ACTIVE_EFFORT=${EFFORT:-${CFG_EFFORT:-<codex-default>}}"
  exit 0
fi

if [[ -z "$PROMPT_FILE" || ! -f "$PROMPT_FILE" ]]; then
  echo "ERROR: --prompt-file is required and must exist." >&2
  exit 2
fi

TS="$(date +%Y%m%d-%H%M%S)-$$"
OUT_FILE="${OUT_FILE:-/tmp/codex-out-${TS}.txt}"
LOG_FILE="/tmp/codex-log-${TS}.txt"
COMBINED_PROMPT="/tmp/codex-prompt-${TS}.txt"
trap 'rm -f "$COMBINED_PROMPT"' EXIT

if [[ "$MODE" == "review" ]]; then
  cat > "$COMBINED_PROMPT" <<'EOF'
[硬性要求 - 只读事实核查（证伪优先）]
1. 你只做事实核查与找错，严禁修改任何文件。
2. 证伪优先、禁止顺从：不要因为作者说“已通过”就附和，主动构造能打穿方案或代码的具体反例、不存在的 API/字段、参数或类型错配、边界条件漏洞、逻辑矛盾，以及外部不可信输入缺失的必要校验。
3. 若本轮是针对已修复问题的复查（recheck），只核查上一轮指出的问题是否关闭以及是否引入直接回归，不要在复查时不断新开无关的次要建议。
4. 不要提出与当前任务无关的仪式感工程建议（如未要求的冒烟测试、探针脚本、SHA-256 校验、manifest 清单或受控内部参数的冗余 try/except）。
5. 禁止把大日志、整份大文件或宽泛 grep 原样打进 stdout；只列真实问题（附文件与行号）和简明修改方向，没问题就直说没发现实质问题。

---
EOF
else
  cat > "$COMBINED_PROMPT" <<'EOF'
[硬性要求 - 极简实现红线]
1. 最小改动原则：只做任务明确要求的事，不重构无关代码，不为已知且受控的内部输入加多余 try/except、fallback、兼容分支或无用抽象。
2. 严禁仪式感验证：未经明确要求，严禁编写冒烟测试、探针脚本、SHA-256 哈希校验、manifest 清单或额外审计脚本；只跑任务指定的最直接命令。
3. 输出防灌水与止损：禁止把大日志、整份大文件或宽泛 grep 原样打进 stdout（优先精准行号或短脚本聚合）；若连续 2 次尝试失败或存在需求歧义，立即停下来汇报卡点，不要盲猜。
4. 极简汇报：只列改动的文件、核心改动点、验证命令与真实结果，不写客套话、空话和长篇论证。

---
EOF
fi

cat "$PROMPT_FILE" >> "$COMBINED_PROMPT"

MODEL_ARGS=()
if [[ -n "$MODEL" ]]; then
  MODEL_ARGS+=(-m "$MODEL")
fi
if [[ -n "$EFFORT" ]]; then
  MODEL_ARGS+=(-c "model_reasoning_effort=\"$EFFORT\"")
fi

EXIT_CODE=0
case "$MODE" in
  exec)
    CMD=("$CODEX_BIN" exec --skip-git-repo-check --approve-for-me -C "$WORKDIR")
    if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
      CMD+=("${MODEL_ARGS[@]}")
    fi
    CMD+=(--color never -o "$OUT_FILE")
    if [[ "$USE_WORKTREE" == "true" ]]; then
      CMD+=(--worktree)
    fi
    CMD+=(-)
    "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2>&1 || EXIT_CODE=$?
    ;;
  review)
    CMD=("$CODEX_BIN" exec --skip-git-repo-check -C "$WORKDIR" -s read-only)
    if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
      CMD+=("${MODEL_ARGS[@]}")
    fi
    CMD+=(--color never -o "$OUT_FILE" -)
    "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2>&1 || EXIT_CODE=$?
    ;;
  resume)
    (
      cd "$WORKDIR"
      CMD=("$CODEX_BIN" exec resume --skip-git-repo-check)
      if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
        CMD+=("${MODEL_ARGS[@]}")
      fi
      CMD+=(-o "$OUT_FILE")
      if [[ -n "$SESSION_ID" ]]; then
        CMD+=("$SESSION_ID")
      else
        CMD+=(--last)
      fi
      CMD+=(-)
      "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2>&1
    ) || EXIT_CODE=$?
    ;;
  *)
    echo "ERROR: unsupported --mode '$MODE' (use setup, exec, review, or resume)" >&2
    exit 2
    ;;
esac

ACTUAL_DIR="$(awk -F': ' '/^workdir: /{print $2; exit}' "$LOG_FILE" || true)"
ACTUAL_SESSION="$(awk -F': ' '/^session id: /{print $2; exit}' "$LOG_FILE" || true)"
ACTUAL_MODEL="$(awk -F': ' '/^model: /{print $2; exit}' "$LOG_FILE" || true)"
ACTUAL_EFFORT="$(awk -F': ' '/^reasoning effort: /{print $2; exit}' "$LOG_FILE" || true)"

if [[ -z "$ACTUAL_DIR" ]]; then
  if [[ "$USE_WORKTREE" == "true" ]]; then
    ACTUAL_DIR="UNKNOWN"
    if [[ "$EXIT_CODE" -eq 0 ]]; then
      EXIT_CODE=1
    fi
  else
    ACTUAL_DIR="$WORKDIR"
  fi
fi
ACTUAL_SESSION="${ACTUAL_SESSION:-$SESSION_ID}"
ACTUAL_MODEL="${ACTUAL_MODEL:-${MODEL:-<codex-default>}}"
ACTUAL_EFFORT="${ACTUAL_EFFORT:-${EFFORT:-<codex-default>}}"

if [[ "$EXIT_CODE" -eq 0 ]]; then
  echo "STATUS=ok"
else
  echo "STATUS=failed (exit_code=${EXIT_CODE})"
fi
echo "MODE=${MODE} MODEL=${ACTUAL_MODEL} EFFORT=${ACTUAL_EFFORT}"
echo "EXEC_DIR=${ACTUAL_DIR}"
echo "SESSION_ID=${ACTUAL_SESSION}"
echo "OUTPUT_FILE=${OUT_FILE}"
echo "LOG_FILE=${LOG_FILE}"
exit "$EXIT_CODE"
