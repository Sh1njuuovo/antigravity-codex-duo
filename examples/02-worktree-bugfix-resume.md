# Case 2: Isolated `--worktree` Bug Fix + Exact `--session` Follow-Up

**Goal:** Demonstrate safe execution against a dirty working tree using `--worktree`, followed by a second-turn refinement in the exact same Codex session via `--mode resume --session <SESSION_ID>`.

**Environment:** `codex-cli 0.163.0`, `gpt-6.1-sol` (`effort=medium`), Python 3 `unittest`.

---

## Initial Setup

* A small `FixedWindowLimiter` (`rate_limiter.py`) with two classic boundary bugs (`>` instead of `>=` on both window expiry and request count limit).
* The primary repository (`/tmp/demo-bugfix`) intentionally contains an uncommitted edit (`M README.md`) to simulate a dirty working tree.

---

## Turn 1: Bug Fix in Managed Git Worktree (`--mode exec --worktree`)

```text
STATUS=ok
MODE=exec MODEL=gpt-6.1-sol EFFORT=medium
EXEC_DIR=~/.codex/worktrees/7ae8/demo-bugfix
SESSION_ID=01a23c7e-0a00-77c1-9a1f-0c9928294322
OUTPUT_FILE=/tmp/case2-step1-out.txt
LOG_FILE=/tmp/codex-log-20261203-232022-84764.txt
```

* **Elapsed:** 26 s
* **Raw log kept in `/tmp`:** 119 lines / 4,775 bytes
* **Worktree diff (`EXEC_DIR`):** `rate_limiter.py | 4 ++--` (surgical 2-line fix; unit test passed)
* **Primary repo status:** `M README.md` (100% untouched)

---

## Turn 2: Follow-Up Feature in Same Session (`--mode resume --session`)

Using the returned `SESSION_ID` and `EXEC_DIR`, Gemini dispatched a second-turn instruction to add `remaining(self, key: str, now: float) -> int` plus 1 unit test without re-explaining prior context:

```text
STATUS=ok
MODE=resume MODEL=gpt-6.1-sol EFFORT=medium
EXEC_DIR=~/.codex/worktrees/7ae8/demo-bugfix
SESSION_ID=01a23c7e-0a00-77c1-9a1f-0c9928294322
OUTPUT_FILE=/tmp/case2-step2-out.txt
LOG_FILE=/tmp/codex-log-20261203-232138-85107.txt
```

* **Elapsed:** 49 s
* **Raw log kept in `/tmp`:** 133 lines / 5,623 bytes
* **Cumulative worktree diff:** 2 files changed, +18 / -2 lines
* **Primary repo status:** `M README.md` (still completely untouched)

## Verified Cumulative Diff (`rate_limiter.py`)

```diff
     def allow(self, key: str, now: float) -> bool:
         start, count = self._state.get(key, (now, 0))
-        if now - start > self.window_seconds:
+        if now - start >= self.window_seconds:
             start, count = now, 0
-        if count > self.limit:
+        if count >= self.limit:
             return False
         self._state[key] = (start, count + 1)
         return True
+
+    def remaining(self, key: str, now: float) -> int:
+        start, count = self._state.get(key, (now, 0))
+        if now - start >= self.window_seconds:
+            return self.limit
+        return self.limit - count
```

## Key Takeaway

Across two turns, **252 lines (10.4 KB)** of raw Codex logs stayed out of the primary chat, the dirty main workspace was never polluted, and `EXEC_DIR` + `SESSION_ID` kept both diff inspection and session resumption pinned to the exact same worktree and conversation.
