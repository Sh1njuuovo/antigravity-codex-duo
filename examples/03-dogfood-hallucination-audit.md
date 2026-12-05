# Case 3: Dogfooding — Reverse Hallucination Audit on `antigravity-codex-duo` Itself

**Goal:** Show a real, publicly verifiable example of Codex catching a genuine CLI hallucination written by Gemini, while Gemini filters out scope creep and ships a minimal fix.

**Verifiable Git History:**
* Before audit: [`d392539`](https://github.com/Sh1njuuovo/antigravity-codex-duo/commit/d392539)
* After audit & fix: [`1c44abf`](https://github.com/Sh1njuuovo/antigravity-codex-duo/commit/1c44abf)

---

## What Happened

1. **Gemini wrote the initial release (`d392539`)**:
   In `skills/codex-commander/scripts/run_codex.sh`, Gemini assumed `codex exec resume` accepted the same `--color never` flag as `codex exec`, and used `resume --last` without tracking `EXEC_DIR` or `SESSION_ID` for `--worktree`.
2. **Codex audited the repository in read-only mode (`codex-cli 0.163.0`)**:
   Codex verified every subcommand flag against the local binary and caught concrete defects:
   * **Breaking hallucination:** `codex exec resume --color never` fails immediately with `error: unexpected argument '--color' found`.
   * **Worktree blind spot:** When `--worktree` is enabled, checking `git diff` in the original `<WORKDIR>` misses changes made inside the managed worktree, and `resume --last` risks resuming the wrong concurrent session.
   * **Diff audit gaps:** `git diff` alone misses staged edits and untracked file contents.
3. **Gemini filtered the feedback and kept the fix lean (`1c44abf`)**:
   * **Adopted:** Removed `--color never` from `resume`, added `EXEC_DIR` and `SESSION_ID` extraction + `--session <id>`, upgraded diff inspection to `git diff HEAD` + untracked file reads, and tightened documentation accuracy.
   * **Intentionally rejected:** Declined heavier suggestions (such as pre-run dirty-tree snapshotting or structured JSON event parsing that would introduce a `jq` dependency), keeping `run_codex.sh` ~110 lines of zero-dependency Bash.

## Key Takeaway

Bidirectional collaboration works best when neither model has unchecked authority: Codex catches factual CLI/API hallucinations that Gemini can overlook, and Gemini prevents Codex's review from expanding a lightweight script into an over-engineered framework.
