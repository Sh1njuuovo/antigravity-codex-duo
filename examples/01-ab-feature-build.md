# Case 1: Feature Implementation A/B Comparison (Bare `codex exec` vs. `antigravity-codex-duo`)

**Goal:** Measure how much raw execution noise `antigravity-codex-duo` keeps out of the primary Gemini conversation while delivering the same verified feature implementation.

**Environment:** `codex-cli 0.163.0`, `gpt-6.1-sol` (`effort=medium`), Python 3 `unittest`.

---

## Task Specification

Add two methods to a minimal in-memory `TaskStore` (`task_store.py`) and cover them in `test_task_store.py`:
1. `search(query: str, tag: Optional[str] = None) -> List[Task]`: case-insensitive substring match on `title`, with optional exact `tag` filter.
2. `delete(task_id: int) -> bool`: delete by ID, returning `True` if removed else `False`.

---

## Measured A/B Results

| Metric | Bare `codex exec` | `antigravity-codex-duo` (`exec` + isolated `flash` translator) |
| :--- | :--- | :--- |
| **Codex Wall-Clock Time** | 39 s | 30 s (+ ~15 s isolated translation) |
| **Raw Log Volume Generated** | 186 lines / 7,245 bytes | 185 lines / 7,156 bytes (kept in `/tmp`) |
| **Text Entering Primary Chat** | **186 lines / 7,245 bytes** | **18 lines / ~695 bytes** (6-line metadata + 12-line brief) |
| **Primary Context Reduction** | Baseline | **~90.3% smaller** |
| **Diff Footprint (`git diff --stat`)** | 2 files, +52 lines (`task_store.py` +11, `test_task_store.py` +41) | 2 files, +51 lines (`task_store.py` +10, `test_task_store.py` +41) |
| **Unrequested Defensive Bloat** | 0 | 0 (verified via `git diff HEAD`) |
| **Verification (`unittest`)** | Passed (6 tests, `OK`) | Passed (6 tests, `OK`) |

---

## Actual Metadata Returned to Primary Chat (`run_codex.sh`)

```text
STATUS=ok
MODE=exec MODEL=gpt-6.1-sol EFFORT=medium
EXEC_DIR=/tmp/demo-task-api
SESSION_ID=01a23c7c-8610-7402-aadf-ca523a0bfccb
OUTPUT_FILE=/tmp/case1-cmd-out.txt
LOG_FILE=/tmp/codex-log-20261203-231843-84520.txt
```

## Verified Core Diff (`task_store.py`)

```diff
+    def search(self, query: str, tag: Optional[str] = None) -> List[Task]:
+        query = query.lower()
+        return [
+            task for task in self._tasks.values()
+            if query in task.title.lower() and (tag is None or tag in task.tags)
+        ]
+
+    def delete(self, task_id: int) -> bool:
+        return self._tasks.pop(task_id, None) is not None
```

## Key Takeaway

Even on a small 2-file feature, a raw `codex exec` run produces ~185 lines (~7.2 KB) of terminal trace. `antigravity-codex-duo` keeps the entire raw transcript out of the primary conversation and delivers an audited, 18-line factual brief grounded in `git diff HEAD`.

*(Scope note: The ~90.3% reduction measures raw text entering the primary conversation only; it does not include the lightweight `flash` translator subagent's own token usage or the ~15 s translation step.)*
