#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DASHBOARD_PY="${SCRIPT_DIR}/dashboard.py"
SCHEMA_FILE="${SCRIPT_DIR}/report.schema.json"
NO_SCHEMA="${CODEX_DUO_NO_SCHEMA:-0}"
CODEX_BIN="${CODEX_BIN:-codex}"
DASHBOARD_PORT="${CODEX_DUO_PORT:-8765}"
DATA_DIR="${CODEX_DUO_DATA_DIR:-$HOME/.cache/antigravity-codex-duo}"
NO_UI="${CODEX_DUO_NO_UI:-0}"

MODE="exec"
MODEL="${CODEX_MODEL:-}"
EFFORT="${CODEX_EFFORT:-}"
WORKDIR="$(pwd)"
PROMPT_FILE=""
TITLE=""
OUT_FILE=""
SESSION_ID=""
CONVERSATION_ID="${CODEX_DUO_CONVERSATION_ID:-}"
USE_WORKTREE="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode|--model|--effort|--cd|--prompt-file|--title|--out|--session|--conversation)
      if [[ -z "${2:-}" || "${2:-}" == --* ]]; then
        echo "ERROR: $1 requires a value" >&2
        exit 2
      fi
      ;;
  esac
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --effort) EFFORT="$2"; shift 2 ;;
    --cd) WORKDIR="$2"; shift 2 ;;
    --prompt-file) PROMPT_FILE="$2"; shift 2 ;;
    --title) TITLE="$2"; shift 2 ;;
    --out) OUT_FILE="$2"; shift 2 ;;
    --session) SESSION_ID="$2"; shift 2 ;;
    --conversation) CONVERSATION_ID="$2"; shift 2 ;;
    --worktree) USE_WORKTREE="true"; shift 1 ;;
    --no-ui) NO_UI="1"; shift 1 ;;
    --no-schema) NO_SCHEMA=1; shift 1 ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

case "$MODE" in
  setup|ui|exec|review|resume) ;;
  *)
    echo "ERROR: unsupported --mode '$MODE' (use setup, ui, exec, review, or resume)" >&2
    exit 2
    ;;
esac
if [[ ! -d "$WORKDIR" ]]; then
  echo "ERROR: --cd directory does not exist: $WORKDIR" >&2
  exit 2
fi
if [[ "$USE_WORKTREE" == "true" && "$MODE" != "exec" ]]; then
  echo "ERROR: --worktree requires --mode exec" >&2
  exit 2
fi

[[ "$WORKDIR" == /* ]] || WORKDIR="$PWD/$WORKDIR"
[[ "$DATA_DIR" == /* ]] || DATA_DIR="$PWD/$DATA_DIR"
export CODEX_DUO_DATA_DIR="$DATA_DIR"

CONFIG_FILE="${CODEX_HOME:-$HOME/.codex}/config.toml"
CFG_MODEL=""
CFG_EFFORT=""
if [[ -f "$CONFIG_FILE" && -r "$CONFIG_FILE" ]]; then
  config_value() {
    awk -v key="$1" -F'["\047]' '
      /^[[:space:]]*\[/ {exit}
      $1 ~ "^[[:space:]]*" key "[[:space:]]*=[[:space:]]*$" {print $2; exit}
    ' "$CONFIG_FILE"
  }
  CFG_MODEL="$(config_value model)"
  CFG_EFFORT="$(config_value model_reasoning_effort)"
elif [[ "$MODE" == "setup" ]]; then
  echo "CONFIG=not_read (missing or unreadable: $CONFIG_FILE)"
fi
EFFECTIVE_MODEL="${MODEL:-${CFG_MODEL:-<codex-default>}}"
EFFECTIVE_EFFORT="${EFFORT:-${CFG_EFFORT:-<codex-default>}}"

if [[ -z "$CONVERSATION_ID" && -n "${ANTIGRAVITY_SOURCE_METADATA:-}" ]] && command -v python3 >/dev/null 2>&1; then
  CONVERSATION_ID="$(python3 - <<'PY'
import json, os
try:
    source = json.loads(os.environ["ANTIGRAVITY_SOURCE_METADATA"])
    conversation_id = source.get("rootConversationId") or source.get("conversationId") or source.get("tool", {}).get("conversationId", "")
    if isinstance(conversation_id, str):
        print(conversation_id)
except (json.JSONDecodeError, AttributeError):
    pass
PY
)"
fi

if [[ "$MODE" == "ui" ]]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "STATUS=failed"
    echo "ERROR=python3 is required for local dashboard"
    exit 1
  fi
  if ! URL="$(python3 "$DASHBOARD_PY" --ensure --port "$DASHBOARD_PORT")"; then
    echo "STATUS=failed"
    echo "ERROR=dashboard failed to start on port $DASHBOARD_PORT (see $DATA_DIR/dashboard-server.log)"
    exit 1
  fi
  echo "STATUS=ok"
  echo "DASHBOARD_URL=${URL}${CONVERSATION_ID:+/#conv=${CONVERSATION_ID}}"
  exit 0
fi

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
  echo "STATUS=ok"
  echo "CODEX_BIN=${RESOLVED_BIN}"
  echo "CODEX_VERSION=${VERSION}"
  echo "ACTIVE_MODEL=${EFFECTIVE_MODEL} ACTIVE_EFFORT=${EFFECTIVE_EFFORT}"
  echo "DASHBOARD_PORT=${DASHBOARD_PORT}"
  exit 0
fi

if [[ -z "$PROMPT_FILE" || ! -f "$PROMPT_FILE" ]]; then
  echo "ERROR: --prompt-file is required and must exist." >&2
  exit 2
fi

RUN_ID="$(date +%Y%m%d-%H%M%S)-$$"
RUN_DIR="${DATA_DIR}/runs/${RUN_ID}"
mkdir -p "$RUN_DIR"
cp "$PROMPT_FILE" "${RUN_DIR}/prompt.md"

LOG_FILE="${RUN_DIR}/events.jsonl"
STDERR_FILE="${RUN_DIR}/stderr.log"
COMBINED_PROMPT="${RUN_DIR}/combined-prompt.tmp"
trap 'rm -f "$COMBINED_PROMPT"' EXIT

if [[ "$MODE" == "review" ]]; then
  cat > "$COMBINED_PROMPT" <<'EOF'
[只读查错要求]
1. 你只做事实核查与找错，严禁修改任何文件。
2. 禁止顺从附和：主动构造能打穿方案或代码的具体反例，重点查不存在的 API/字段、参数或类型错配、边界漏洞、逻辑矛盾，以及外部不可信输入缺失的必要校验。
3. 若本轮是针对已修复问题的复查（recheck），只核查上一轮指出的问题是否修好以及是否引入直接回归，不要在复查时不断新开无关的次要建议。
4. 不要提出与当前任务无关的外围检查脚本或受控内部参数的冗余异常捕获建议。
5. 禁止把大日志、整份大文件或宽泛 grep 原样打进 stdout；只列真实问题（附文件与行号）和简明修改方向，没问题就直说没发现实质问题。

---
EOF
else
  cat > "$COMBINED_PROMPT" <<'EOF'
[极简实现要求]
1. 最小改动：只做任务明确要求的事，不重构无关代码，不为已知且受控的内部输入加多余异常捕获、兼容分支或无用抽象。
2. 严禁多余产物：未经明确要求，不要自行编写额外的外围检查脚本或哈希清单，不要新建或改写任何 .md 文档文件，也不要在代码中写冗长的说明性注释；验证只跑任务指定的最直接命令。
3. 输出简洁与止损：禁止把大日志、整份大文件或宽泛 grep 原样打进 stdout（优先精准行号或短脚本聚合）；若连续 2 次尝试失败或存在需求歧义，立即停下来汇报卡点，不要盲猜。
4. 简短汇报：只列改动的文件、核心改动点、验证命令与真实结果，不写客套话和长篇论证。

---
EOF
fi

cat "$PROMPT_FILE" >> "$COMBINED_PROMPT"
if [[ -n "$OUT_FILE" ]]; then
  [[ "$OUT_FILE" == /* ]] || OUT_FILE="$PWD/$OUT_FILE"
  mkdir -p "$(dirname "$OUT_FILE")"
  : > "$OUT_FILE"
else
  OUT_FILE="$RUN_DIR/output.txt"
fi

STARTED_AT="$(date +%s)"
write_meta() {
  local st="$1"
  local rc="$2"
  local fin="$3"
  local edir="$4"
  local sid="$5"
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$RUN_DIR/meta.json" "$st" "$rc" "$STARTED_AT" "$fin" "$MODE" "$EFFECTIVE_MODEL" "$EFFECTIVE_EFFORT" "$WORKDIR" "$edir" "$USE_WORKTREE" "$sid" "$$" "$OUT_FILE" "$CONVERSATION_ID" "$TITLE" <<'PY'
import json, sys
path, st, rc, started, fin, mode, model, effort, workdir, edir, wt, sid, pid, output_file, conversation_id, title = sys.argv[1:]
data = {
    "status": st,
    "exit_code": int(rc) if rc != "" else None,
    "started_at": int(started),
    "finished_at": int(fin) if fin != "" else None,
    "mode": mode,
    "title": title,
    "model": model,
    "effort": effort,
    "workdir": workdir,
    "output_file": output_file,
    "exec_dir": edir,
    "use_worktree": (wt == "true"),
    "session_id": sid,
    "conversation_id": conversation_id,
    "pid": int(pid),
}
with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
PY
  fi
}

write_meta "running" "" "" "" "$SESSION_ID"

DASHBOARD_URL=""
if [[ "$NO_UI" != "1" ]] && command -v python3 >/dev/null 2>&1 && [[ -f "$DASHBOARD_PY" ]]; then
  if BASE_URL="$(python3 "$DASHBOARD_PY" --ensure --port "$DASHBOARD_PORT" 2>/dev/null)"; then
    DASHBOARD_URL="${BASE_URL}/#run=${RUN_ID}"
  fi
fi

echo "RUN_ID=${RUN_ID}"
if [[ -n "$DASHBOARD_URL" ]]; then
  echo "DASHBOARD_URL=${DASHBOARD_URL}"
fi

MODEL_ARGS=()
if [[ -n "$MODEL" ]]; then
  MODEL_ARGS+=(-m "$MODEL")
fi
if [[ -n "$EFFORT" ]]; then
  MODEL_ARGS+=(-c "model_reasoning_effort=\"$EFFORT\"")
fi

SCHEMA_ARGS=()
if [[ "$MODE" != "review" && "$NO_SCHEMA" != "1" && -f "$SCHEMA_FILE" ]]; then
  SCHEMA_ARGS=(--output-schema "$SCHEMA_FILE")
fi

EXIT_CODE=0
case "$MODE" in
  exec)
    CMD=("$CODEX_BIN" exec --skip-git-repo-check --approve-for-me -C "$WORKDIR")
    if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
      CMD+=("${MODEL_ARGS[@]}")
    fi
    if [[ ${#SCHEMA_ARGS[@]} -gt 0 ]]; then
      CMD+=("${SCHEMA_ARGS[@]}")
    fi
    CMD+=(--json -o "$OUT_FILE")
    if [[ "$USE_WORKTREE" == "true" ]]; then
      CMD+=(--worktree)
    fi
    CMD+=(-)
    "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2> "$STDERR_FILE" || EXIT_CODE=$?
    ;;
  review)
    CMD=("$CODEX_BIN" exec --skip-git-repo-check -C "$WORKDIR" -s read-only)
    if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
      CMD+=("${MODEL_ARGS[@]}")
    fi
    CMD+=(--json -o "$OUT_FILE" -)
    "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2> "$STDERR_FILE" || EXIT_CODE=$?
    ;;
  resume)
    (
      cd "$WORKDIR"
      CMD=("$CODEX_BIN" exec resume --skip-git-repo-check)
      if [[ ${#MODEL_ARGS[@]} -gt 0 ]]; then
        CMD+=("${MODEL_ARGS[@]}")
      fi
      if [[ ${#SCHEMA_ARGS[@]} -gt 0 ]]; then
        CMD+=("${SCHEMA_ARGS[@]}")
      fi
      CMD+=(--json -o "$OUT_FILE")
      if [[ -n "$SESSION_ID" ]]; then
        CMD+=("$SESSION_ID")
      else
        CMD+=(--last)
      fi
      CMD+=(-)
      "${CMD[@]}" < "$COMBINED_PROMPT" > "$LOG_FILE" 2> "$STDERR_FILE"
    ) || EXIT_CODE=$?
    ;;
esac

ACTUAL_SESSION=""
if command -v python3 >/dev/null 2>&1 && [[ -f "$LOG_FILE" ]]; then
  ACTUAL_SESSION="$(python3 - "$LOG_FILE" <<'PY' || true
import json, sys
with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
    for line in f:
        line = line.strip()
        if not line: continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") == "thread.started" and obj.get("thread_id"):
            print(obj["thread_id"])
            break
PY
)"
fi
ACTUAL_SESSION="${ACTUAL_SESSION:-$SESSION_ID}"

ACTUAL_DIR=""
if [[ "$USE_WORKTREE" == "true" ]]; then
  if [[ -n "$ACTUAL_SESSION" ]] && command -v python3 >/dev/null 2>&1; then
    ACTUAL_DIR="$(python3 "$DASHBOARD_PY" --resolve-cwd "$ACTUAL_SESSION" 2>/dev/null || true)"
  fi
  if [[ -z "$ACTUAL_DIR" ]]; then
    ACTUAL_DIR="UNKNOWN"
    if [[ "$EXIT_CODE" -eq 0 ]]; then
      EXIT_CODE=1
    fi
  fi
else
  ACTUAL_DIR="$WORKDIR"
fi

if [[ -f "$LOG_FILE" ]] && command -v python3 >/dev/null 2>&1; then
  python3 "$DASHBOARD_PY" --export-commands "$LOG_FILE" > "$RUN_DIR/commands.txt" || true
fi
if [[ "$MODE" != "review" ]]; then
  if [[ "$ACTUAL_DIR" != "UNKNOWN" ]] && git -C "$ACTUAL_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    BASE=HEAD
    if ! git -C "$ACTUAL_DIR" rev-parse --verify -q HEAD >/dev/null; then
      BASE="$(git -C "$ACTUAL_DIR" hash-object -t tree /dev/null)"
    fi
    git -C "$ACTUAL_DIR" status --short > "$RUN_DIR/status.txt" || true
    git -C "$ACTUAL_DIR" diff --stat "$BASE" > "$RUN_DIR/diff.stat" 2>/dev/null || true
    git -C "$ACTUAL_DIR" diff "$BASE" 2>/dev/null | {
      head -c 65536
      if IFS= read -r -n 1; then
        printf '\n… [diff truncated at 64 KB]\n'
      fi
    } > "$RUN_DIR/diff.patch" || true
  fi
fi

FINISHED_AT="$(date +%s)"
if [[ "$EXIT_CODE" -eq 0 ]]; then
  write_meta "ok" "$EXIT_CODE" "$FINISHED_AT" "$ACTUAL_DIR" "$ACTUAL_SESSION"
  echo "STATUS=ok"
else
  write_meta "failed" "$EXIT_CODE" "$FINISHED_AT" "$ACTUAL_DIR" "$ACTUAL_SESSION"
  echo "STATUS=failed (exit_code=${EXIT_CODE})"
fi
echo "MODE=${MODE} MODEL=${EFFECTIVE_MODEL} EFFORT=${EFFECTIVE_EFFORT}"
echo "EXEC_DIR=${ACTUAL_DIR}"
echo "SESSION_ID=${ACTUAL_SESSION}"
echo "OUTPUT_FILE=${OUT_FILE}"
echo "LOG_FILE=${LOG_FILE}"
[[ ! -f "$RUN_DIR/commands.txt" ]] || echo "COMMANDS_FILE=$RUN_DIR/commands.txt"
[[ ! -f "$RUN_DIR/status.txt" ]] || echo "STATUS_FILE=$RUN_DIR/status.txt"
exit "$EXIT_CODE"
