#!/usr/bin/env python3
"""
Zero-dependency local live dashboard for antigravity-codex-duo.
Serves a clean light-mode workbench on 127.0.0.1 (localhost only) using Python 3 stdlib.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("CODEX_DUO_PORT", "8765"))
PLUGIN_ID = "antigravity-codex-duo"
RUN_ID_RE = re.compile(r"^(?!\.{1,2}\Z)[A-Za-z0-9._-]+\Z")
DIFF_LIMIT = 64 * 1024


def get_data_dir() -> Path:
    base = os.environ.get("CODEX_DUO_DATA_DIR")
    if base:
        return Path(base).expanduser()
    return Path.home() / ".cache" / "antigravity-codex-duo"


def get_runs_dir() -> Path:
    d = get_data_dir() / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def is_pid_alive(pid: Optional[int]) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def extract_title(prompt_text: str, mode: str) -> str:
    heading = re.search(r"^# [ \t]*(\S.*)", prompt_text, re.MULTILINE)
    if heading:
        h = heading.group(1).replace("`", "").strip()
        return h if len(h) <= 36 else h[:35].rstrip() + "…"

    fallback = ""
    in_goal = False
    for raw in prompt_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("##"):
            in_goal = line[2:].strip() in ("目标", "Goal", "Objective")
            continue
        if line.startswith("#") or line.startswith("---"):
            continue
        cleaned = re.sub(r"^[0-9]+[\.\)]\s*|^[-*]\s*", "", line)
        cleaned = cleaned.replace("`", "").strip()
        cleaned = re.sub(r"^(?:请帮我|帮我|请)\s*", "", cleaned)
        cleaned = re.sub(r"^(?:为\s*\S+\s+|对\s*\S+?\s*做一轮\s*)", "", cleaned)
        sentence = re.split(r"[。！？!?；;]|\.(?=\s|$)", cleaned, maxsplit=1)[0].strip()
        if not sentence:
            continue
        title = sentence if len(sentence) <= 36 else sentence[:35].rstrip() + "…"
        if in_goal:
            return title
        if not fallback:
            fallback = title
    return fallback or f"Codex {mode} run"


def resolve_rollout_cwd(session_id: str) -> Optional[str]:
    if not session_id:
        return None
    codex_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    pattern = str(codex_home / "sessions" / "**" / f"*{session_id}*.jsonl")
    matches = glob.glob(pattern, recursive=True)
    if not matches:
        return None
    try:
        with open(matches[0], "r", encoding="utf-8", errors="replace") as f:
            first = json.loads(f.readline())
        cwd = (first.get("payload") or {}).get("cwd")
        return cwd if isinstance(cwd, str) and cwd else None
    except Exception:
        return None


def parse_events_file(events_path: Path) -> Dict[str, Any]:
    try:
        stat = events_path.stat()
    except FileNotFoundError:
        return {"events": [], "thread_id": None, "usage": None, "commands_count": 0,
                "files_changed": [], "last_agent_message": "", "warnings_count": 0}
    return _parse_events(events_path, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=64)
def _parse_events(events_path: Path, mtime_ns: int, size: int) -> Dict[str, Any]:
    events: List[Dict[str, Any]] = []
    thread_id: Optional[str] = None
    usage: Optional[Dict[str, Any]] = None
    commands_count = 0
    files_changed: List[str] = []
    last_agent_message = ""
    warnings_count = 0

    # Merge item.started / item.updated / item.completed by item.id so live items update in place
    item_index: Dict[str, int] = {}

    with open(events_path, "r", encoding="utf-8", errors="replace") as f:
        for idx, raw in enumerate(f, 1):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                events.append({"seq": idx, "kind": "raw", "text": line[:500]})
                continue

            etype = obj.get("type", "")
            if etype == "thread.started":
                tid = obj.get("thread_id")
                if tid:
                    thread_id = tid
                events.append({"seq": idx, "kind": "session", "thread_id": tid})
            elif etype == "turn.started":
                events.append({"seq": idx, "kind": "turn_started"})
            elif etype == "turn.completed":
                usage = obj.get("usage")
                events.append({"seq": idx, "kind": "turn_completed", "usage": usage})
            elif etype == "turn.failed":
                err = obj.get("error")
                msg = err.get("message") if isinstance(err, dict) else str(err or obj)
                events.append({"seq": idx, "kind": "error", "severity": "error", "message": msg})
            elif etype == "error":
                msg = obj.get("message") or json.dumps(obj, ensure_ascii=False)
                is_retry = "Reconnecting" in msg
                events.append({
                    "seq": idx,
                    "kind": "notice" if is_retry else "error",
                    "severity": "warn" if is_retry else "error",
                    "message": msg,
                })
            elif etype in ("item.started", "item.updated", "item.completed"):
                item = obj.get("item") if isinstance(obj.get("item"), dict) else {}
                item_id = item.get("id") or f"anon_{idx}"
                itype = item.get("type", "")

                if itype == "error":
                    msg = item.get("message", "")
                    if "ignoring" in msg and "unrecognized configuration setting" in msg:
                        warnings_count += 1
                        continue
                    entry = {"seq": idx, "kind": "error", "severity": "warn", "message": msg}
                elif itype == "command_execution":
                    status = item.get("status") or ("in_progress" if etype == "item.started" else "completed")
                    output = item.get("aggregated_output") or ""
                    if len(output) > 6000:
                        output = output[:6000] + "\n… [truncated for display]"
                    entry = {
                        "seq": idx,
                        "kind": "command",
                        "id": item_id,
                        "command": item.get("command", ""),
                        "status": status,
                        "exit_code": item.get("exit_code"),
                        "output": output,
                    }
                    if item_id not in item_index:
                        commands_count += 1
                elif itype == "file_change":
                    changes = item.get("changes") or []
                    for ch in changes:
                        p = ch.get("path") if isinstance(ch, dict) else None
                        if p and p not in files_changed:
                            files_changed.append(p)
                    entry = {
                        "seq": idx,
                        "kind": "file_change",
                        "id": item_id,
                        "status": item.get("status", "completed"),
                        "changes": changes,
                    }
                elif itype == "agent_message":
                    text = item.get("text", "")
                    if text:
                        last_agent_message = text
                    entry = {"seq": idx, "kind": "agent_message", "id": item_id, "text": text}
                elif itype == "reasoning":
                    text = item.get("text", "")
                    if not text:
                        continue
                    entry = {"seq": idx, "kind": "reasoning", "id": item_id, "text": text}
                elif itype == "web_search":
                    entry = {"seq": idx, "kind": "web_search", "id": item_id, "query": item.get("query", "")}
                elif itype == "todo_list":
                    entry = {"seq": idx, "kind": "todo_list", "id": item_id, "items": item.get("items") or []}
                else:
                    entry = {
                        "seq": idx,
                        "kind": "other",
                        "id": item_id,
                        "item_type": itype,
                        "text": json.dumps(item, ensure_ascii=False)[:400],
                    }

                if item_id in item_index and itype != "error":
                    events[item_index[item_id]] = entry
                else:
                    item_index[item_id] = len(events)
                    events.append(entry)

    return {
        "events": events,
        "thread_id": thread_id,
        "usage": usage,
        "commands_count": commands_count,
        "files_changed": files_changed,
        "last_agent_message": last_agent_message,
        "warnings_count": warnings_count,
    }


def format_patch(raw: bytes) -> str:
    patch = raw[:DIFF_LIMIT].decode("utf-8", errors="replace")
    if len(raw) > DIFF_LIMIT:
        patch += "\n… [diff truncated at 64 KB]\n"
    return patch


def read_live_git_diff(exec_dir: str) -> Dict[str, str]:
    empty = {"stat": "", "patch": "", "status": ""}
    if not exec_dir or exec_dir == "UNKNOWN" or not os.path.isdir(exec_dir):
        return empty
    git = ["git", "-C", exec_dir]
    try:
        status = subprocess.run(git + ["status", "--short"], capture_output=True, timeout=4)
        if status.returncode:
            return empty
        base = "HEAD"
        if subprocess.run(git + ["rev-parse", "--verify", "-q", "HEAD"], capture_output=True, timeout=3).returncode:
            base = subprocess.check_output(git + ["hash-object", "-t", "tree", os.devnull], timeout=3).decode().strip()
        stat = subprocess.run(git + ["diff", "--stat", base], capture_output=True, timeout=4)
        patch = subprocess.run(git + ["diff", base], capture_output=True, timeout=4)
        return {
            "stat": stat.stdout.decode(errors="replace"),
            "patch": format_patch(patch.stdout),
            "status": status.stdout.decode(errors="replace"),
        }
    except (OSError, subprocess.SubprocessError):
        return empty


def read_meta(run_dir: Path) -> Optional[Dict[str, Any]]:
    meta_path = run_dir / "meta.json"
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_run_summary(run_dir: Path, meta=None, parsed=None) -> Optional[Dict[str, Any]]:
    if meta is None:
        meta = read_meta(run_dir)
    if meta is None:
        return None
    status = meta.get("status", "running")
    pid = meta.get("pid")
    if status == "running" and pid and not is_pid_alive(pid):
        status = "interrupted"

    started_at = meta.get("started_at") or int(run_dir.stat().st_mtime)
    finished_at = meta.get("finished_at")
    if status == "interrupted" and not finished_at:
        finished_at = max((int(p.stat().st_mtime) for p in run_dir.iterdir() if p.is_file()), default=started_at)
    elapsed = max(0, finished_at - started_at) if finished_at else max(0, int(time.time()) - started_at)

    prompt_path = run_dir / "prompt.md"
    prompt_text = prompt_path.read_text(encoding="utf-8", errors="replace") if prompt_path.exists() else ""
    title = meta.get("title") or extract_title(prompt_text, meta.get("mode", "exec"))

    if parsed is None:
        parsed = parse_events_file(run_dir / "events.jsonl")
    session_id = meta.get("session_id") or parsed["thread_id"] or ""
    exec_dir = meta.get("exec_dir") or meta.get("workdir") or ""
    if meta.get("use_worktree") and (not meta.get("exec_dir")) and session_id:
        resolved = resolve_rollout_cwd(session_id)
        if resolved:
            exec_dir = resolved

    return {
        "run_id": run_dir.name,
        "conversation_id": meta.get("conversation_id", ""),
        "title": title,
        "status": status,
        "mode": meta.get("mode", "exec"),
        "model": meta.get("model") or "<codex-default>",
        "effort": meta.get("effort") or "<codex-default>",
        "workdir": meta.get("workdir", ""),
        "exec_dir": exec_dir,
        "use_worktree": bool(meta.get("use_worktree")),
        "session_id": session_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "elapsed_seconds": elapsed,
        "exit_code": meta.get("exit_code"),
        "commands_count": parsed["commands_count"],
        "files_changed_count": len(parsed["files_changed"]),
        "files_preview": list(dict.fromkeys(Path(p).name for p in parsed["files_changed"]))[:3],
        "usage": parsed["usage"],
    }


def load_run_detail(run_id: str) -> Optional[Dict[str, Any]]:
    if not RUN_ID_RE.match(run_id):
        return None
    run_dir = get_runs_dir() / run_id
    if not run_dir.is_dir():
        return None
    meta = read_meta(run_dir)
    if meta is None:
        return None
    parsed = parse_events_file(run_dir / "events.jsonl")
    summary = load_run_summary(run_dir, meta, parsed)

    prompt_path = run_dir / "prompt.md"
    out_path = Path(meta.get("output_file") or run_dir / "output.txt")
    if not out_path.is_file():
        out_path = run_dir / "output.txt"
    stderr_path = run_dir / "stderr.log"
    diff_patch_path = run_dir / "diff.patch"
    diff_stat_path = run_dir / "diff.stat"

    summary["prompt"] = prompt_path.read_text(encoding="utf-8", errors="replace") if prompt_path.exists() else ""
    summary["output"] = out_path.read_text(encoding="utf-8", errors="replace") if out_path.is_file() else ""
    summary["output"] = summary["output"] or parsed["last_agent_message"]
    summary["stderr"] = stderr_path.read_text(encoding="utf-8", errors="replace")[:8000] if stderr_path.exists() else ""
    summary["events"] = parsed["events"]
    summary["files_changed"] = parsed["files_changed"]
    summary["warnings_count"] = parsed["warnings_count"]

    status_path = run_dir / "status.txt"
    summary["git_status"] = ""
    if diff_patch_path.exists() or diff_stat_path.exists() or status_path.exists():
        if status_path.exists():
            summary["git_status"] = status_path.read_text(encoding="utf-8", errors="replace")
        summary["diff_stat"] = diff_stat_path.read_text(encoding="utf-8", errors="replace") if diff_stat_path.exists() else ""
        summary["diff_patch"] = ""
        if diff_patch_path.exists():
            with diff_patch_path.open("rb") as patch:
                summary["diff_patch"] = format_patch(patch.read(DIFF_LIMIT + 1))
    elif summary["mode"] != "review":
        live_diff = read_live_git_diff(summary["exec_dir"])
        summary["git_status"] = live_diff["status"]
        summary["diff_stat"] = live_diff["stat"]
        summary["diff_patch"] = live_diff["patch"]
    else:
        summary["diff_stat"] = ""
        summary["diff_patch"] = ""

    return summary


_cleanup_lock = threading.Lock()
_last_cleanup = None


def cleanup_old_runs(before_ts: int) -> int:
    deleted = 0
    with _cleanup_lock:
        for d in get_runs_dir().iterdir():
            if not RUN_ID_RE.fullmatch(d.name) or d.is_symlink() or not d.is_dir():
                continue
            meta = read_meta(d) or {}
            started = meta.get("started_at")
            if started is None:
                started = d.stat().st_mtime
            if started >= before_ts:
                continue
            if meta.get("status") == "running" and is_pid_alive(meta.get("pid")):
                continue
            shutil.rmtree(d)
            deleted += 1
    return deleted


def maybe_cleanup_runs() -> None:
    global _last_cleanup
    try:
        days = int(os.environ.get("CODEX_DUO_RETENTION_DAYS", "7"))
    except ValueError:
        days = 0
    now = int(time.time())
    key = (get_data_dir(), days)
    if _last_cleanup and _last_cleanup[0] == key and now - _last_cleanup[1] < 3600:
        return
    _last_cleanup = (key, now)
    if days > 0:
        cleanup_old_runs(now - days * 86400)


def list_runs(limit: Optional[int] = 40) -> List[Dict[str, Any]]:
    maybe_cleanup_runs()
    runs_dir = get_runs_dir()
    runs = []
    for d in runs_dir.iterdir():
        if not RUN_ID_RE.fullmatch(d.name) or not d.is_dir():
            continue
        meta = read_meta(d)
        if meta is None:
            continue
        started = meta.get("started_at")
        key = time.strftime("%Y%m%d-%H%M%S", time.localtime(started)) if started else d.name
        runs.append((key, d, meta))
    runs.sort(reverse=True)
    return [load_run_summary(d, meta) for _, d, meta in runs[:limit]]


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Antigravity × Codex Duo — 实时看板</title>
<style>
  :root {
    color-scheme: light;
    --bg: #F7F7F4;
    --sidebar: #FBFAF8;
    --terminal: #F5F6F8;
    --add: #E4F7EC;
    --del: #FDEAE9;
    --accent-line: #B7C4F2;
    --surface: #FFFFFF;
    --surface-subtle: #F0F0EE;
    --border: rgba(15, 23, 42, 0.08);
    --border-strong: rgba(15, 23, 42, 0.14);
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    --text: #18181B;
    --text-sec: #52525B;
    --text-muted: #71717A;
    --blue: #4557B5;
    --blue-bg: #EEF1FD;
    --green: #087657;
    --green-bg: #ECFDF5;
    --red: #BE3038;
    --red-bg: #FEF2F2;
    --amber: #99570A;
    --amber-bg: #FFFBEB;
    --violet: #7C3AED;
    --violet-bg: #F5F3FF;
    --mono: "SF Mono", "JetBrains Mono", Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Inter", "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif;
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #111214;
    --sidebar: #151619;
    --surface: #18191C;
    --surface-subtle: #24262B;
    --terminal: #141519;
    --border: #2B2D33;
    --border-strong: #40434B;
    --shadow: 0 1px 2px #0002;
    --text: #EDEEF1;
    --text-sec: #B9BDC7;
    --text-muted: #979CA9;
    --blue: #A5B7FF;
    --blue-bg: #232D4B;
    --accent-line: #526599;
    --green: #76DBAC;
    --green-bg: #17382E;
    --red: #FF9A9F;
    --red-bg: #422429;
    --amber: #F2C17B;
    --amber-bg: #372C1E;
    --violet: #C9ABFF;
    --violet-bg: #322647;
    --add: #153328;
    --del: #3A2026;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: var(--sans);
    font-variant-numeric: tabular-nums;
    background: var(--bg);
    color: var(--text);
    font-size: 14px;
    line-height: 1.55;
    height: 100vh;
    overflow: hidden;
    display: flex;
  }
  /* Sidebar */
  .sidebar {
    width: 304px;
    min-width: 240px;
    background: var(--sidebar);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    height: 100vh;
  }
  .brand {
    padding: 16px 18px 14px;
    border-bottom: 1px solid var(--border);
  }
  .brand-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .brand-title {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 15px;
    font-weight: 650;
    letter-spacing: -0.02em;
    color: var(--text);
  }
  .live-pill {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11px;
    font-weight: 500;
    color: var(--green);
  }
  .theme-button {
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: var(--text-sec);
    cursor: pointer;
  }
  .theme-button:hover { background: var(--surface-subtle); color: var(--text); }
  [data-theme="light"] .sun, [data-theme="dark"] .moon { display: none; }
  .live-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
  }
  .brand-sub {
    margin-top: 8px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    color: var(--text-sec);
  }
  .run-filters { gap: 6px; flex-wrap: wrap; margin: 16px 0 12px; }
  .segments {
    display: flex;
    flex: 1;
    padding: 3px;
    background: var(--surface-subtle);
    border-radius: 9px;
  }
  .run-filters button {
    font: inherit;
    flex: 1;
    white-space: nowrap;
    color: var(--text-sec);
    background: transparent;
    border: 0;
    border-radius: 6px;
    padding: 4px 5px;
    cursor: pointer;
  }
  .run-filters button[aria-pressed="true"] {
    color: var(--text);
    background: var(--surface);
    box-shadow: var(--shadow), 0 0 0 1px var(--border);
  }
  .run-filters button:disabled { opacity: .5; cursor: default; }
  #cleanup { flex: none; margin-left: auto; font-size: 11px; color: var(--text-muted); }
  #cleanup:hover { color: var(--text); background: var(--surface-subtle); }
  #todayUsage:not(:empty) {
    margin-top: 12px;
    padding: 10px 12px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: var(--shadow);
    font-size: 12px;
  }
  .usage-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    margin-top: 8px;
    color: var(--text-muted);
    font-size: 11px;
  }
  .usage-row span { display: grid; gap: 2px; }
  .usage-row span:last-child { text-align: right; }
  .usage-row b { color: var(--text); font-size: 14px; letter-spacing: -.025em; }
  .usage-row span:last-child b { color: var(--green); }
  .meter { height: 4px; margin-top: 9px; background: var(--surface-subtle); border-radius: 4px; overflow: hidden; }
  .meter span { display: block; height: 100%; background: var(--green); border-radius: inherit; }
  .run-day { padding: 14px 12px 6px; font-size: 11px; font-weight: 550; color: var(--text-muted); }
  .toggle-label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    user-select: none;
  }
  .runs-list {
    flex: 1;
    overflow-y: auto;
    padding: 8px;
  }
  .run-item {
    padding: 10px 12px;
    border-radius: 8px;
    cursor: pointer;
    border: 1px solid transparent;
    margin-bottom: 4px;
    transition: background 0.12s, border-color 0.12s;
  }
  .run-item:hover { background: var(--surface-subtle); }
  .run-item.active {
    position: relative;
    background: var(--surface);
    border-color: var(--border-strong);
    box-shadow: var(--shadow);
  }
  .run-item.active::before {
    content: "";
    position: absolute;
    inset: 10px auto 10px 3px;
    width: 3px;
    border-radius: 3px;
    background: var(--blue);
  }
  .run-item-top {
    display: flex;
    align-items: center;
    gap: 7px;
    margin-bottom: 4px;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .dot-running { background: var(--blue); animation: pulse 1.4s ease-in-out infinite; }
  .dot-ok { background: var(--green); }
  .dot-failed, .dot-interrupted { background: var(--red); }
  @keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.4; transform: scale(0.82); }
  }
  .run-item-title {
    font-size: 13px;
    font-weight: 550;
    color: var(--text);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    flex: 1;
  }
  .run-item-sub {
    font: 11px/1.3 var(--mono);
    color: var(--text-muted);
    margin: 0 0 3px 15px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .run-item-meta {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: var(--text-muted);
    padding-left: 15px;
  }
  .run-item-meta span:nth-child(2) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .run-item-meta span:last-child { margin-left: auto; white-space: nowrap; }
  .badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 7px;
    border-radius: 5px;
    font-size: 11px;
    font-weight: 550;
    line-height: 1.5;
  }
  .badge-exec, .badge-resume { background: var(--blue-bg); color: var(--blue); }
  .badge-review { background: var(--violet-bg); color: var(--violet); }
  .badge-ok { background: var(--green-bg); color: var(--green); }
  .badge-running { background: var(--blue-bg); color: var(--blue); }
  .badge-failed, .badge-interrupted { background: var(--red-bg); color: var(--red); }
  .badge-neutral { background: var(--surface-subtle); color: var(--text-sec); }

  /* Main pane */
  .main {
    flex: 1;
    display: flex;
    flex-direction: column;
    height: 100vh;
    overflow: hidden;
  }
  .empty-state {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: var(--text-sec);
    padding: 32px;
    text-align: center;
  }
  .empty-state svg { margin-bottom: 14px; }
  .empty-state h2 { font-size: 16px; letter-spacing: -0.02em; color: var(--text); margin-bottom: 6px; }
  .empty-state p { font-size: 13px; max-width: 420px; color: var(--text-muted); }

  .header {
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    padding: 18px 24px 0;
  }
  .header-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }
  .header-title {
    font-size: 20px;
    font-weight: 650;
    letter-spacing: -0.02em;
    overflow-wrap: anywhere;
    color: var(--text);
  }
  .header-status {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }
  .timer {
    font-family: var(--mono);
    font-size: 12.5px;
    color: var(--text-sec);
  }
  .metadata, .chips, .stats-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px 12px;
    font-size: 12px;
    overflow-wrap: anywhere;
  }
  .metadata { margin-top: 9px; gap: 8px 18px; }
  .chips { gap: 6px; color: var(--text-sec); }
  .model { font: 12px var(--mono); color: var(--text); }
  .stats-row { color: var(--text-muted); }
  .copyable {
    border: 0;
    background: transparent;
    color: inherit;
    font: inherit;
    cursor: pointer;
    overflow-wrap: anywhere;
  }
  .copyable:hover { color: var(--blue); text-decoration: underline; }
  .copyable code { font: 11.5px var(--mono); }
  .tabs { margin-top: 10px; display: flex; gap: 20px; }
  .tab {
    padding: 8px 2px 10px;
    font-size: 13px;
    font-weight: 550;
    color: var(--text-sec);
    cursor: pointer;
    border-bottom: 2px solid transparent;
    transition: color .18s ease, border-color .18s ease;
  }
  .tab:hover { color: var(--text); }
  .tab.active { color: var(--blue); border-bottom-color: var(--blue); }
  .tab-count { background: var(--surface-subtle); border-radius: 10px; padding: 1px 6px; font-size: 11px; }
  .tab.active .tab-count { background: var(--blue-bg); }

  .content {
    flex: 1;
    overflow-y: auto;
    padding: 20px 24px 40px;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: var(--shadow);
    margin-bottom: 14px;
    overflow: hidden;
  }
  .card-head {
    padding: 10px 14px;
    background: var(--bg);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text-sec);
  }
  .card-body { padding: 12px 14px; }
  .report-top { display: flex; align-items: center; justify-content: space-between; }
  .report-top code { color: var(--text-muted); font: 12px var(--mono); }
  .report { padding: clamp(16px, 3vw, 28px); overflow-wrap: anywhere; font-size: 13px; }
  .report .badge, .header-status .badge { border-radius: 999px; padding: 2px 9px; }
  .report p { margin-top: 10px; font-size: 14px; line-height: 1.75; }
  .report p, .report li { white-space: pre-wrap; }
  .report h4 { margin: 18px 0 6px; font-size: 12px; color: var(--text-sec); }
  .report ul { padding-left: 18px; }
  .report .files, .report .commands { list-style: none; padding: 0; font: 12px/1.6 var(--mono); }
  .report .files { display: flex; flex-wrap: wrap; gap: 6px; }
  .files li { padding: 3px 7px; background: var(--bg); border: 1px solid var(--border); border-radius: 5px; }
  .commands li { display: flex; gap: 10px; padding: 6px 0; }
  .commands li::before { content: "$"; color: var(--text-muted); }
  .commands li + li { border-top: 1px solid var(--border); }
  .report details { margin-top: 18px; border-top: 1px solid var(--border); }
  .report summary { padding-top: 12px; color: var(--text-sec); font-size: 12px; }
  .report pre { margin-top: 10px; padding: 12px; background: var(--bg); border-radius: 6px; }
  details > summary {
    display: flex;
    align-items: center;
    gap: 9px;
    list-style: none;
    cursor: pointer;
    user-select: none;
  }
  details > summary::-webkit-details-marker { display: none; }
  details > summary::before {
    content: "";
    flex: none;
    border: 4px solid transparent;
    border-right: 0;
    border-left: 6px solid var(--text-muted);
    transition: transform .15s ease;
  }
  details[open] > summary::before { transform: rotate(90deg); }
  summary.card-head > :first-child, summary.ev-head > :first-child { flex: 1; }
  pre {
    font-family: var(--mono);
    font-size: 12px;
    line-height: 1.55;
    white-space: pre-wrap;
    word-break: break-word;
    color: var(--text);
  }

  /* Timeline */
  .timeline { position: relative; padding-left: 20px; }
  .timeline::before {
    content: "";
    position: absolute;
    left: 6px;
    top: 8px;
    bottom: 8px;
    width: 1px;
    background: var(--border);
  }
  .ev {
    position: relative;
    margin-bottom: 12px;
  }
  .ev-dot {
    position: absolute;
    left: -18px;
    top: 13px;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    border: 2px solid var(--surface);
    background: var(--border-strong);
  }
  .ev-dot.cmd-run { background: var(--blue); animation: pulse 1.4s infinite; }
  .ev-dot.cmd-ok { background: var(--green); }
  .ev-dot.cmd-fail { background: var(--red); }
  .ev-dot.file { background: var(--green); }
  .ev-dot.msg { background: var(--blue); }
  .ev-dot.warn { background: var(--amber); }
  .ev-dot.err { background: var(--red); }

  .ev-card {
    box-shadow: var(--shadow);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 9px;
    overflow: hidden;
  }
  .ev-head {
    padding: 9px 13px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 12.5px;
  }
  .quiet { background: var(--sidebar); box-shadow: none; }
  .quiet .card-head { background: transparent; border: 0; font-weight: 500; }
  .quiet pre { color: var(--text-sec); }
  .message { border-left: 3px solid var(--accent-line); }
  .message .ev-head { color: var(--blue); font-weight: 600; padding-bottom: 0; }
  .terminal { background: var(--terminal); }
  .terminal[open] .ev-cmd { white-space: pre-wrap; overflow-wrap: anywhere; }
  .ev-cmd::before { content: "$ "; color: var(--green); }
  .ev-cmd {
    font-family: var(--mono);
    font-size: 12px;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex: 1;
  }
  .ev-out {
    border-top: 1px solid var(--border);
    background: var(--surface);
    padding: 10px 13px;
    max-height: 280px;
    overflow-y: auto;
  }
  .ev-msg {
    padding: 11px 14px;
    font-size: 13.5px;
    color: var(--text);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .ev-reasoning {
    padding: 9px 13px;
    font-size: 12.5px;
    color: var(--text-sec);
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
  .ev-notice {
    padding: 8px 12px;
    font-size: 12.5px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--amber-bg);
    color: var(--amber);
  }
  .ev-error {
    padding: 9px 12px;
    font-size: 12.5px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--red-bg);
    color: var(--red);
  }
  .file-list { padding: 4px 14px 9px; }
  .file-row {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 5px 0;
    font: 12px/1.6 var(--mono);
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
  .file-row .badge { min-width: 28px; justify-content: center; flex: none; }

  /* Diff viewer */
  .diff-file .card-head { font: 550 12px/1.6 var(--mono); overflow-wrap: anywhere; }
  .diff-file:not([open]) summary { border-bottom: 0; }
  .diff-code { overflow-x: auto; font: 12px/1.7 var(--mono); }
  .diff-rows { width: max-content; min-width: 100%; }
  .diff-line {
    display: grid;
    grid-template-columns: 7ch 7ch 3ch auto;
    white-space: pre;
    padding-right: 12px;
  }
  .diff-line span { color: var(--text-muted); text-align: right; padding-right: 1ch; user-select: none; }
  .diff-line .sign { color: inherit; text-align: center; padding: 0; }
  .diff-add { background: var(--add); box-shadow: inset 2px 0 var(--green); }
  .diff-del { background: var(--del); box-shadow: inset 2px 0 var(--red); }
  .diff-add .sign { color: var(--green); }
  .diff-del .sign { color: var(--red); }
  .diff-hunk { background: var(--blue-bg); color: var(--blue); padding: 4px 12px; white-space: pre; }
  .diff-note { padding: 6px 14px; color: var(--text-muted); font-size: 12px; }
  .truncated { padding: 8px 14px; background: var(--amber-bg); color: var(--amber); border-radius: 8px; }

  .muted-note { font-size: 12px; color: var(--text-muted); margin-top: 8px; }
  @media (max-width: 760px) {
    .sidebar { width: 254px; min-width: 254px; }
    .brand-title { font-size: 13px; }
    .brand-row { gap: 4px; }
    .usage-row b { font-size: 12px; }
    .header-title { font-size: 17px; }
    .header-top { gap: 8px; }
    .brand { padding: 12px; }
    .tabs { gap: 10px; flex-wrap: wrap; }
    .header, .content { padding-left: 14px; padding-right: 14px; }
  }
  @media (max-width: 680px) {
    body { flex-direction: column; height: auto; overflow: auto; }
    .sidebar, .main { width: 100%; min-width: 0; height: auto; flex: none; }
    .sidebar { border-right: 0; border-bottom: 1px solid var(--border); }
    .brand { padding: 8px 12px; }
    #todayUsage:not(:empty) { margin-top: 6px; padding: 6px 10px; }
    .usage-row, .meter { margin-top: 4px; }
    .usage-row span { display: flex; align-items: baseline; gap: 5px; }
    .usage-row span:last-child { justify-content: flex-end; }
    .run-filters { margin: 8px 0 0; }
    .runs-list { flex: none; max-height: min(26vh, 220px); padding: 4px; }
    .run-day, .run-item { padding: 6px 8px; margin-bottom: 0; }
    .run-item-sub { margin-bottom: 2px; font-size: 10.5px; }
    .main, .content { overflow: visible; }
    .header { padding: 12px 12px 0; }
    .header-top { flex-wrap: wrap; }
    .content { flex: none; padding: 12px; }
  }
</style>
</head>
<body>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-row">
        <span class="brand-title">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <g id="duo-mark">
              <circle cx="4.5" cy="10.5" r="4" fill="currentColor"/>
              <circle cx="11.5" cy="5.5" r="4" fill="var(--blue)"/>
            </g>
          </svg>
          Antigravity × Codex
        </span>
        <span class="live-pill" id="connPill"><span class="live-dot"></span>Live</span>
        <button class="theme-button" id="themeToggle" onclick="toggleTheme()" aria-label="切换深色主题">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path class="moon" d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z"/>
            <g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></g>
          </svg>
        </button>
      </div>
      <div id="todayUsage"></div>
      <div class="brand-sub run-filters">
        <div class="segments">
          <button id="convView" aria-pressed="false" disabled onclick="setView('conv')">本对话</button>
          <button id="todayView" aria-pressed="true" onclick="setView('today')">今天</button>
          <button id="allView" aria-pressed="false" onclick="setView('all')">全部</button>
        </div>
        <button id="cleanup" hidden onclick="cleanupHistory()">清理历史</button>
      </div>
      <div class="brand-sub">
        <span id="runCount">今天 0 个</span>
        <label class="toggle-label">
          <input type="checkbox" id="autoFollow" checked>
          <span>自动追踪最新</span>
        </label>
      </div>
    </div>
    <div class="runs-list" id="runsList"></div>
  </aside>

  <main class="main" id="mainPane">
    <div class="empty-state">
      <svg width="32" height="32" viewBox="0 0 16 16" aria-hidden="true"><use href="#duo-mark"/></svg>
      <h2>等待 Codex 任务</h2>
      <p>任务开始后，这里会显示执行进度和代码变更。</p>
    </div>
  </main>

<script>
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const button = document.getElementById('themeToggle');
  button.title = theme === 'dark' ? '切换浅色主题' : '切换深色主题';
  button.setAttribute('aria-label', button.title);
}

function toggleTheme() {
  const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  applyTheme(theme);
  try { localStorage.setItem('duo-theme', theme); } catch {}
}

let initialTheme = 'light';
try {
  if (localStorage.getItem('duo-theme') === 'dark') initialTheme = 'dark';
} catch {}
applyTheme(initialTheme);

let runs = [];
let view = 'today';
let activeConvId = '';
let pinnedConvId = '';
let initialLoad = true;

function hostConversationId() {
  const rawSearch = typeof window.__ANTIGRAVITY_SIDECAR_SEARCH__ === 'string'
    ? window.__ANTIGRAVITY_SIDECAR_SEARCH__
    : location.search;
  return window.sidecar?.conversationId
    || new URLSearchParams(rawSearch).get('conversationId')
    || window.__DUO_HOST_CONV__
    || '';
}

function apiFetch(url, options) {
  return window.sidecar?.fetch ? window.sidecar.fetch(url, options) : fetch(url, options);
}
const mainPane = document.getElementById('mainPane');
const waiting = mainPane.innerHTML;
let selectedId = null;
let activeTab = 'timeline';
let currentDetail = null;
let lastHash = '';
const detailStates = new Map();

function esc(s) {
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function fmtDur(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(sec / 60), s = sec % 60;
  return m > 0 ? `${m}m ${String(s).padStart(2,'0')}s` : `${s}s`;
}

function fmtTime(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function statusLabel(st) {
  if (st === 'running') return '执行中';
  if (st === 'ok') return '已完成';
  if (st === 'interrupted') return '已中断';
  return '失败';
}

function copyText(text, el) {
  if (!text) return;
  navigator.clipboard?.writeText(text);
  if (el.copyTimer) return;
  const old = el.innerHTML;
  el.innerHTML = '已复制';
  el.copyTimer = setTimeout(() => {
    el.innerHTML = old;
    el.copyTimer = null;
  }, 1000);
}

const dateFormat = new Intl.DateTimeFormat('sv-SE');

function runDay(run) {
  return dateFormat.format(run.started_at * 1000);
}

function renderSidebar() {
  const now = new Date();
  const today = dateFormat.format(now);
  now.setDate(now.getDate() - 1);
  const yesterday = dateFormat.format(now);
  const todayRuns = runs.filter(r => runDay(r) === today);
  const visible = view === 'conv' ? runs.filter(r => r.conversation_id === activeConvId)
    : view === 'all' ? runs : todayRuns;
  let selected = visible.find(r => r.run_id === selectedId);
  if (!selected) {
    if (selectedId) history.replaceState(null, '', location.pathname + location.search);
    selected = visible[0];
    selectedId = selected?.run_id ?? null;
    currentDetail = null;
    mainPane.innerHTML = waiting;
  }
  if (pinnedConvId) {
    activeConvId = pinnedConvId;
  } else if (selected?.conversation_id) {
    activeConvId = selected.conversation_id;
  }
  document.getElementById('convView').disabled = !activeConvId;
  for (const name of ['conv', 'today', 'all']) {
    document.getElementById(name + 'View').setAttribute('aria-pressed', view === name);
  }
  document.getElementById('cleanup').hidden = !runs.some(r => runDay(r) < today && r.status !== 'running');
  let input = 0, output = 0, cached = 0;
  for (const r of view === 'conv' ? visible : todayRuns) {
    if (!r.usage) continue;
    input += r.usage.input_tokens || 0;
    output += r.usage.output_tokens || 0;
    cached += r.usage.cached_input_tokens || 0;
  }
  const hitRate = input ? Math.round(cached * 100 / input) + '%' : '暂无';
  const compact = new Intl.NumberFormat('zh-CN', {notation: 'compact', maximumFractionDigits: 1});
  document.getElementById('todayUsage').innerHTML = input || output ? `
    <strong>${view === 'conv' ? '本对话' : '今日'} Token</strong>
    <div class="usage-row">
      <span title="${input.toLocaleString()}">输入<b>${compact.format(input)}</b></span>
      <span title="${output.toLocaleString()}">输出<b>${compact.format(output)}</b></span>
      <span>缓存命中率<b>${hitRate}</b></span>
    </div>
    ${input ? `<div class="meter"><span style="width:${hitRate}"></span></div>` : ''}
  ` : '';
  const scope = {conv: '本对话', today: '今天', all: '共'}[view];
  document.getElementById('runCount').textContent = `${scope} ${visible.length} 个`;
  const box = document.getElementById('runsList');
  if (!visible.length) {
    box.innerHTML = `<div class="run-day">${view === 'all' ? '暂无运行记录' : scope + '暂无任务'}</div>`;
    return;
  }
  let previousDay;
  box.innerHTML = visible.map(r => {
    const day = runDay(r);
    const label = day === today ? '今天' : day === yesterday ? '昨天' : day;
    const heading = view !== 'today' && day !== previousDay ? `<div class="run-day">${label}</div>` : '';
    previousDay = day;
    let subtitle = (r.files_preview || []).slice(0, 2).join(' · ');
    if (!subtitle) {
      subtitle = (r.workdir || '').split('/').filter(Boolean).pop();
    } else if (r.files_changed_count > 2) {
      subtitle += ` +${r.files_changed_count - 2}`;
    }
    return `${heading}
    <div class="run-item ${r.run_id === selectedId ? 'active' : ''}" data-run="${esc(r.run_id)}" onclick="location.hash = 'run=' + this.dataset.run">
      <div class="run-item-top">
        <span class="dot dot-${esc(r.status)}"></span>
        <span class="run-item-title" title="${esc(r.title)}">${esc(r.title)}</span>
      </div>
      ${subtitle ? `<div class="run-item-sub">${esc(subtitle)}</div>` : ''}
      <div class="run-item-meta">
        <span class="badge badge-${esc(r.mode)}">${esc(r.mode)}</span>
        <span>${esc(r.model)}</span>
        <span>${fmtDur(r.elapsed_seconds)}</span>
      </div>
    </div>
    `;
  }).join('');
}

function setView(name) {
  view = name;
  renderSidebar();
  fetchDetail();
}

async function cleanupHistory() {
  if (!confirm('清理今天之前的历史记录？正在运行的任务会保留。')) return;
  const res = await apiFetch('/api/runs/cleanup', {method: 'POST'});
  if (res.ok) await refreshRuns();
}

function fileRow(code, path) {
  const tone = code.includes('D') || code.includes('U') ? 'failed'
    : code === '??' || code.includes('A') ? 'ok'
    : code.includes('R') ? 'review' : 'exec';
  return `<div class="file-row"><span class="badge badge-${tone}">${esc(code)}</span>${esc(path)}</div>`;
}

function gitPath(path) {
  if (!path.startsWith('"')) return path;
  return path.slice(1, -1).replace(/(?:\\[0-7]{3})+|\\["\\]/g, part => {
    if (part.length === 2) return part[1];
    const bytes = part.slice(1).split('\\').map(octal => parseInt(octal, 8));
    return new TextDecoder().decode(new Uint8Array(bytes));
  });
}

function renderDiffFile(block) {
  const [header, ...lines] = block.split('\n');
  let path = gitPath(header.replace(/^.*? ("?b\/)/, '$1')).replace(/^b\//, '');
  let added = 0, deleted = 0;
  let oldLine, newLine;
  const rows = [];
  for (const line of lines) {
    if (!line) continue;
    const hunk = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk) {
      oldLine = Number(hunk[1]);
      newLine = Number(hunk[2]);
      rows.push(`<div class="diff-hunk">${esc(line)}</div>`);
      continue;
    }
    if (oldLine === undefined) {
      if (line.startsWith('+++ ') && line !== '+++ /dev/null') {
        path = gitPath(line.slice(4).trimEnd()).replace(/^b\//, '');
      }
      if (/^(index |--- |\+\+\+ |similarity index )/.test(line)) continue;
    }
    const sign = line[0];
    if (oldLine === undefined || !' +-'.includes(sign)) {
      rows.push(`<div class="diff-note">${esc(line)}</div>`);
      continue;
    }
    const before = sign === '+' ? '' : oldLine++;
    const after = sign === '-' ? '' : newLine++;
    let tone = '';
    if (sign === '+') {
      added++;
      tone = 'diff-add';
    } else if (sign === '-') {
      deleted++;
      tone = 'diff-del';
    }
    rows.push(`<div class="diff-line ${tone}"><span>${before}</span><span>${after}</span><span class="sign">${sign}</span>${esc(line.slice(1))}</div>`);
  }
  return `<details class="card diff-file" data-key="diff-file-${esc(path)}" open>
    <summary class="card-head">
      <span>${esc(path)}</span>
      <span class="badge badge-ok">+${added}</span>
      <span class="badge badge-failed">-${deleted}</span>
    </summary>
    <div class="diff-code"><div class="diff-rows">${rows.join('')}</div></div>
  </details>`;
}

function renderDiff(stat, patch, status) {
  if (!stat && !patch && !status) {
    return '<div class="card"><div class="card-body muted-note">当前无代码改动（只读审阅或尚未修改文件）。</div></div>';
  }
  let html = '';
  if (status) {
    const rows = status.split('\n').filter(Boolean).map(line => {
      const path = line.slice(3).split(' -> ').map(gitPath).join(' -> ');
      return fileRow(line.slice(0, 2).trim(), path);
    });
    html += `<div class="card"><div class="card-head">工作区状态</div><div class="file-list">${rows.join('')}</div></div>`;
  }
  if (patch) {
    const [body, truncated] = patch.split(/^(… \[diff truncated.*)$/m);
    html += body.split(/^diff --git /m).slice(1).map(renderDiffFile).join('');
    if (truncated) html += `<div class="truncated">${esc(truncated)}</div>`;
  } else if (stat) {
    html += `<div class="card"><div class="card-head">改动统计</div><div class="card-body"><pre>${esc(stat)}</pre></div></div>`;
  }
  return html;
}

function renderTimeline(d) {
  let html = '';
  if (d.prompt) {
    html += `
      <details class="card quiet" data-key="prompt" open>
        <summary class="card-head">
          <span>主控派发任务书</span>
          <span style="font-weight:400;color:var(--text-muted);">${d.prompt.length} 字符</span>
        </summary>
        <div class="card-body"><pre>${esc(d.prompt)}</pre></div>
      </details>
    `;
  }

  const items = (d.events || []).filter(e => !['session', 'turn_started', 'turn_completed'].includes(e.kind));
  if (!items.length) {
    html += `<div class="card"><div class="card-body" style="color:var(--text-sec);">${
      d.status === 'running' ? 'Codex 已启动，正在分析任务与读取上下文…' : '暂无事件记录。'
    }</div></div>`;
    return html;
  }

  html += '<div class="timeline">';
  for (const e of items) {
    if (e.kind === 'command') {
      const running = e.status === 'in_progress';
      const failed = !running && e.exit_code !== 0 && e.exit_code !== null;
      const dotCls = running ? 'cmd-run' : (failed ? 'cmd-fail' : 'cmd-ok');
      const pill = running
        ? '<span class="badge badge-running">运行中…</span>'
        : (failed ? `<span class="badge badge-failed">exit ${esc(e.exit_code)}</span>` : '<span class="badge badge-ok">exit 0</span>');
      const hasOut = e.output && e.output.trim().length > 0;
      html += `
        <div class="ev">
          <span class="ev-dot ${dotCls}"></span>
          <details class="ev-card terminal" data-key="event-${esc(e.id)}" ${failed ? 'open' : ''}>
            <summary class="ev-head">
              <span class="ev-cmd" title="${esc(e.command)}">${esc(e.command)}</span>
              ${pill}
            </summary>
            ${hasOut ? `<div class="ev-out"><pre>${esc(e.output)}</pre></div>` : ''}
          </details>
        </div>`;
    } else if (e.kind === 'file_change') {
      const codes = {add: 'A', update: 'M', edit: 'M', delete: 'D', rename: 'R'};
      const rows = (e.changes || []).map(c => fileRow(codes[c.kind] || c.kind || 'M', c.path)).join('');
      html += `
        <div class="ev">
          <span class="ev-dot file"></span>
          <div class="ev-card">
            <div class="ev-head">
              <span style="font-weight:600;color:var(--text-sec);">修改文件</span>
              <span class="badge badge-ok">${esc(e.status || 'completed')}</span>
            </div>
            <div class="file-list">${rows || '<span class="muted-note">文件已更新</span>'}</div>
          </div>
        </div>`;
    } else if (e.kind === 'agent_message') {
      html += `
        <div class="ev">
          <span class="ev-dot msg"></span>
          <div class="ev-card message">
            <div class="ev-head">Codex 发言</div>
            <div class="ev-msg">${esc(e.text)}</div>
          </div>
        </div>`;
    } else if (e.kind === 'reasoning') {
      html += `
        <div class="ev">
          <span class="ev-dot"></span>
          <details class="ev-card quiet" data-key="event-${esc(e.id)}">
            <summary class="ev-head" style="color:var(--text-sec);"><span>思考摘要</span></summary>
            <div class="ev-reasoning">${esc(e.text)}</div>
          </details>
        </div>`;
    } else if (e.kind === 'notice') {
      html += `<div class="ev"><span class="ev-dot warn"></span><div class="ev-notice">${esc(e.message)}</div></div>`;
    } else if (e.kind === 'error') {
      html += `<div class="ev"><span class="ev-dot err"></span><div class="ev-error">${esc(e.message)}</div></div>`;
    } else if (e.kind === 'web_search') {
      html += `<div class="ev"><span class="ev-dot msg"></span><div class="ev-card"><div class="ev-head"><span>🔍 搜索：${esc(e.query)}</span></div></div></div>`;
    }
  }
  html += '</div>';
  if (d.warnings_count > 0) {
    html += `<div class="muted-note">已自动折叠 ${d.warnings_count} 条 Codex 配置忽略警告。</div>`;
  }
  return html;
}

function renderReport(output) {
  const raw = `<pre>${esc(output || '（尚未生成最终回复）')}</pre>`;
  const plain = `<div class="card"><div class="card-body">${raw}</div></div>`;
  let report;
  try {
    report = JSON.parse(output);
  } catch {
    return plain;
  }
  if (typeof report?.status !== 'string' || typeof report.summary !== 'string'
      || ![report.files_changed, report.commands_run, report.open_issues].every(Array.isArray)) return plain;

  function section(title, items, style = '') {
    const heading = `<h4>${title}</h4>`;
    if (!items.length) return heading + '<span class="muted-note">无</span>';
    return heading + `<ul class="${style}">${items.map(item => `<li>${esc(item)}</li>`).join('')}</ul>`;
  }
  const tone = report.status === 'completed' ? 'ok' : report.status === 'failed' ? 'failed' : 'neutral';
  return `<div class="card report">
    <div class="report-top">
      <strong class="badge badge-${tone}">${esc(report.status)}</strong>
      <code>output.txt</code>
    </div>
    <p>${esc(report.summary)}</p>
    ${section('改动文件', report.files_changed, 'files')}
    ${section('已跑命令', report.commands_run, 'commands')}
    ${section('待关注问题', report.open_issues)}
    <details data-key="raw-output-json"><summary>查看原始 JSON</summary>${raw}</details>
  </div>`;
}

function renderOutput(d) {
  let html = renderReport(d.output);
  if (d.stderr && d.stderr.trim()) {
    html += `<div class="card"><div class="card-head" style="color:var(--red);"><span>错误日志 (stderr.log)</span></div><div class="card-body"><pre>${esc(d.stderr)}</pre></div></div>`;
  }
  return html;
}

function renderMain(d) {
  if (!d) return;
  const u = d.usage || {};
  let tokenHtml = '';
  if (u.input_tokens || u.output_tokens) {
    const input = u.input_tokens || 0;
    const cache = input ? Math.round((u.cached_input_tokens || 0) * 100 / input) + '%' : '暂无';
    tokenHtml = `<span>本轮 Token 输入 ${input.toLocaleString()} · 输出 ${(u.output_tokens || 0).toLocaleString()} · 缓存 ${cache}</span>`;
  }

  let bodyHtml = '';
  if (activeTab === 'timeline') bodyHtml = renderTimeline(d);
  else if (activeTab === 'diff') bodyHtml = renderDiff(d.diff_stat, d.diff_patch, d.git_status);
  else bodyHtml = renderOutput(d);

  const pane = document.getElementById('mainPane');
  if (pane.dataset.run !== d.run_id) {
    detailStates.clear();
    pane.dataset.run = d.run_id;
  }
  const prevScroll = pane.querySelector('.content')?.scrollTop || 0;

  pane.innerHTML = `
    <div class="header">
      <div class="header-top">
        <div class="header-title">${esc(d.title)}</div>
        <div class="header-status">
          <span class="badge badge-${esc(d.status)}">${statusLabel(d.status)}</span>
          <span class="timer">${fmtDur(d.elapsed_seconds)}</span>
        </div>
      </div>
      <div class="metadata">
        <div class="chips">
          <span class="badge badge-${esc(d.mode)}">${esc(d.mode)}</span>
          <span class="model">${esc(d.model)} · ${esc(d.effort)}</span>
          ${d.use_worktree ? '<span class="badge badge-review">worktree</span>' : ''}
        </div>
        <div class="stats-row">
          <span>开始于 ${fmtTime(d.started_at)}</span>
          ${tokenHtml}
          ${d.session_id ? `<button class="copyable" title="点击复制 Session ID" data-copy="${esc(d.session_id)}" onclick="copyText(this.dataset.copy, this)">Session <code>${esc(d.session_id.slice(0, 12))}…</code></button>` : ''}
          ${d.exec_dir ? `<button class="copyable" title="点击复制目录：${esc(d.exec_dir)}" data-copy="${esc(d.exec_dir)}" onclick="copyText(this.dataset.copy, this)">目录 <code>${esc(d.exec_dir.split('/').slice(-2).join('/'))}</code></button>` : ''}
        </div>
      </div>
      <div class="tabs">
        <div class="tab ${activeTab === 'timeline' ? 'active' : ''}" onclick="switchTab('timeline')">实时轨迹 <span class="tab-count" title="命令数">${d.commands_count || 0}</span></div>
        <div class="tab ${activeTab === 'diff' ? 'active' : ''}" onclick="switchTab('diff')">代码变更 (Diff) <span class="tab-count" title="改动文件数">${(d.files_changed || []).length}</span></div>
        <div class="tab ${activeTab === 'output' ? 'active' : ''}" onclick="switchTab('output')">最终输出</div>
      </div>
    </div>
    <div class="content" id="contentScroll">${bodyHtml}</div>
  `;
  for (const el of pane.querySelectorAll('details')) {
    const key = el.dataset.key;
    if (detailStates.has(key)) el.open = detailStates.get(key);
    let previous = el.open;
    el.ontoggle = () => {
      if (!el.isConnected || el.open === previous) return;
      previous = el.open;
      detailStates.set(key, el.open);
    };
  }
  const sc = document.getElementById('contentScroll');
  if (sc) sc.scrollTop = prevScroll;
}

function switchTab(tab) {
  activeTab = tab;
  if (currentDetail) renderMain(currentDetail);
}

async function fetchDetail() {
  if (!selectedId) return;
  try {
    const res = await apiFetch(`/api/run?id=${encodeURIComponent(selectedId)}`);
    if (!res.ok) return;
    const data = await res.json();
    if (data.run_id !== selectedId) return;
    const sig = JSON.stringify({...data, elapsed_seconds: undefined});
    const force = !currentDetail || currentDetail.run_id !== data.run_id;
    currentDetail = data;
    if (force || sig !== lastHash) {
      lastHash = sig;
      renderMain(data);
    } else {
      const timerEl = document.querySelector('.timer');
      if (timerEl) timerEl.textContent = fmtDur(data.elapsed_seconds);
    }
  } catch (_) {}
}

function openHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  const run = runs.find(r => r.run_id === params.get('run'));
  const hashConv = params.get('conv') || '';
  const liveConv = hostConversationId();
  if (hashConv) {
    pinnedConvId = hashConv;
    activeConvId = hashConv;
    view = 'conv';
    selectedId = run?.conversation_id === hashConv ? run.run_id : null;
  } else if (liveConv && initialLoad && !params.has('run')) {
    pinnedConvId = liveConv;
    activeConvId = liveConv;
    view = 'conv';
  } else if (run) {
    selectedId = run.run_id;
    if (liveConv) {
      pinnedConvId = liveConv;
      activeConvId = liveConv;
    } else if (run.conversation_id) {
      if (initialLoad) {
        pinnedConvId = run.conversation_id;
        view = 'conv';
      }
      if (!pinnedConvId) activeConvId = run.conversation_id;
    } else if (view === 'conv') {
      view = 'all';
    }
    if (view === 'conv' && run.conversation_id !== activeConvId) view = 'all';
    if (view === 'today' && runDay(run) !== dateFormat.format(new Date())) view = 'all';
  }
}

window.addEventListener('hashchange', () => {
  openHash();
  renderSidebar();
  fetchDetail();
});

async function refreshRuns() {
  try {
    const res = await apiFetch('/api/runs?all=1');
    if (!res.ok) return;
    const previousIds = new Set(runs.map(r => r.run_id));
    runs = await res.json();
    runs.sort((a, b) => b.started_at - a.started_at);
    const liveConv = hostConversationId();
    if (liveConv && liveConv !== pinnedConvId) {
      pinnedConvId = liveConv;
      activeConvId = liveConv;
      if (!initialLoad && view === 'conv') {
        selectedId = null;
        currentDetail = null;
      }
    }
    if (initialLoad) {
      openHash();
      initialLoad = false;
    } else if (document.getElementById('autoFollow').checked) {
      const newRun = runs.find(r => r.status === 'running' && !previousIds.has(r.run_id)
        && (view !== 'conv' || r.conversation_id === activeConvId));
      if (newRun) {
        if (view === 'today' && runDay(newRun) !== dateFormat.format(new Date())) view = 'all';
        selectedId = newRun.run_id;
        history.replaceState(null, '', `#run=${selectedId}`);
      }
    }
    renderSidebar();
    await fetchDetail();
    document.getElementById('connPill').innerHTML = '<span class="live-dot"></span>Live';
  } catch (_) {
    document.getElementById('connPill').textContent = '离线';
  }
}

async function poll() {
  if (document.visibilityState === 'hidden') {
    setTimeout(poll, 2500);
    return;
  }
  await refreshRuns();
  const hasRunning = runs.some(r => r.status === 'running');
  setTimeout(poll, hasRunning ? 1000 : 3500);
}

poll();
</script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: Any, code: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/runs/cleanup":
            self._send_json({"error": "not found"}, code=404)
            return
        midnight = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        self._send_json({"ok": True, "deleted": cleanup_old_runs(midnight)})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health":
            self._send_json({"ok": True, "plugin": PLUGIN_ID, "runs_dir": str(get_runs_dir())})
            return
        if path == "/api/runs":
            self._send_json(list_runs(None) if parsed.query == "all=1" else list_runs())
            return
        if path == "/api/run" or path.startswith("/api/runs/"):
            if path == "/api/run":
                run_id = parse_qs(parsed.query).get("id", [""])[0]
            else:
                run_id = path[len("/api/runs/"):]
            detail = load_run_detail(run_id)
            if detail is None:
                self._send_json({"error": "not found"}, code=404)
            else:
                self._send_json(detail)
            return
        if path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


def health_check(host: str, port: int, timeout: float = 0.5) -> bool:
    url = f"http://{host}:{port}/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.load(resp)
            return data.get("plugin") == PLUGIN_ID or (
                data.get("ok") is True and data.get("runs_dir") == str(get_runs_dir())
            )
    except Exception:
        return False


def ensure_running(host: str, port: int) -> bool:
    if health_check(host, port):
        return True
    log_path = get_data_dir() / "dashboard-server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "ab") as log_f:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--serve", "--host", host, "--port", str(port)],
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=log_f,
            start_new_session=True,
            close_fds=True,
        )
    for _ in range(20):
        time.sleep(0.1)
        if health_check(host, port, timeout=0.3):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Local live dashboard for antigravity-codex-duo")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--serve", action="store_true", help="Run HTTP server in foreground")
    parser.add_argument("--ensure", action="store_true", help="Ensure background server is running")
    parser.add_argument("--resolve-cwd", default="", help="Resolve rollout cwd for a Codex session ID")
    parser.add_argument("--export-commands", type=Path, metavar="EVENTS")
    args = parser.parse_args()

    if args.export_commands:
        for event in parse_events_file(args.export_commands)["events"]:
            if event["kind"] == "command":
                out = event["output"]
                if len(out) > 1500:
                    out = "… [earlier output omitted]\n" + out[-1500:]
                print(f"$ {event['command']}\nexit_code={event['exit_code']}")
                print(out, end="\n\n")
        return 0

    if args.resolve_cwd:
        cwd = resolve_rollout_cwd(args.resolve_cwd)
        if cwd:
            print(cwd)
        return 0

    if args.ensure:
        ok = ensure_running(args.host, args.port)
        print(f"http://{args.host}:{args.port}")
        return 0 if ok else 1

    get_runs_dir()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    try:
        maybe_cleanup_runs()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
