import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/antigravity-codex-duo/scripts"
sys.path.insert(0, str(SCRIPTS))
import dashboard
sys.path.pop(0)


def command_event(output):
    return json.dumps({
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": "echo done",
            "exit_code": 0,
            "aggregated_output": output,
        },
    }) + "\n"


class DuoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.runs = self.root / "data/runs"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.stub = self.root / "codex"
        self.stub.write_text(r"""#!/bin/sh
if [ "$1" = --version ]; then
    echo codex-test
    exit 0
fi
printf '%s\n' "$@" > "$HOME/args"
while [ "$1" != -o ]; do shift; done
echo result > "$2"
cat "$HOME/event"
""")
        self.stub.chmod(0o755)
        (self.root / "event").write_text(command_event("done"))
        (self.root / "prompt").write_text("Check this")
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.root),
            "CODEX_HOME": str(self.root),
            "CODEX_BIN": str(self.stub),
            "CODEX_DUO_DATA_DIR": str(self.runs.parent),
            "CODEX_DUO_NO_UI": "1",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(dashboard._parse_events.cache_clear)

    def run_duo(self, *args, code=0):
        result = subprocess.run(
            ["bash", SCRIPTS / "run_codex.sh", *args],
            cwd=self.repo, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_invalid_arguments_leave_no_runs(self):
        cases = [
            ("--unknown",), ("--model",), ("--out", "--no-ui"),
            ("--conversation",), ("--conversation", "--no-ui"),
            ("--title",), ("--title", "--no-ui"),
            ("--mode", "invalid"), ("--cd", "missing"),
            ("--mode", "review", "--worktree"), ("--mode", "resume", "--worktree"),
        ]
        for args in cases:
            with self.subTest(args=args):
                self.run_duo("--prompt-file", "../prompt", *args, code=2)
        self.run_duo(code=2)
        self.run_duo("--prompt-file", "missing", code=2)
        self.assertFalse(self.runs.exists())

    def test_run_title(self):
        title = "优化 Codex 侧边栏"
        self.run_duo("--prompt-file", "../prompt", "--title", title)
        run, = self.runs.iterdir()
        self.assertEqual(json.loads((run / "meta.json").read_text())["title"], title)
        self.assertEqual(dashboard.load_run_summary(run)["title"], title)

    def test_extract_title(self):
        cases = [
            ("## 目标\n修改布局\n# 看板侧边栏", "看板侧边栏"),
            ("任务说明\n## 目标\n\n- 请帮我为 `看板` 增加筛选。保留布局", "增加筛选"),
            ("## Goal\n帮我对 `dashboard.py` 做一轮代码审查！", "代码审查"),
            ("## Objective\n1. 请优化 `main.mjs`. Keep tests.", "优化 main.mjs"),
        ]
        for prompt, expected in cases:
            with self.subTest(prompt=prompt):
                self.assertEqual(dashboard.extract_title(prompt, "exec"), expected)

    def test_files_preview(self):
        parsed = dashboard.parse_events_file(self.repo / "events.jsonl")
        parsed["files_changed"] = [
            "src/dashboard.py", "ui/main.mjs", "old/dashboard.py", "tests/test_duo.py", "other.py",
        ]
        summary = dashboard.load_run_summary(self.repo, {}, parsed)
        self.assertEqual(summary["files_preview"], ["dashboard.py", "main.mjs", "test_duo.py"])
        self.assertEqual(summary["files_changed_count"], 5)

    def test_conversation_id(self):
        metadata = '{"conversationId":"source","tool":{"conversationId":"nested"}}'
        cases = [
            (["--conversation", "cli"], "env", metadata, "cli"),
            ([], "env", metadata, "env"),
            ([], "", '{"rootConversationId":"root","conversationId":"sub"}', "root"),
            ([], "", metadata, "source"),
            ([], "", '{"tool":{"conversationId":"nested"}}', "nested"),
            ([], "", "invalid", ""),
            ([], "", "", ""),
        ]
        for args, env_id, source, expected in cases:
            with self.subTest(args=args, env_id=env_id, source=source):
                env = {}
                if env_id:
                    env["CODEX_DUO_CONVERSATION_ID"] = env_id
                if source:
                    env["ANTIGRAVITY_SOURCE_METADATA"] = source
                with patch.dict(os.environ, env):
                    output = self.run_duo("--prompt-file", "../prompt", *args)
                run_id = output.split("RUN_ID=")[1].splitlines()[0]
                run = self.runs / run_id
                self.assertEqual(json.loads((run / "meta.json").read_text())["conversation_id"], expected)
                self.assertEqual(dashboard.load_run_summary(run)["conversation_id"], expected)

    def test_setup_config(self):
        self.assertIn("CONFIG=not_read", self.run_duo("--mode", "setup"))
        config = self.root / "config.toml"
        config.write_text("model = 'top'\nmodel_reasoning_effort = \"high\"\n[profiles.test]\nmodel = 'nested'\n")
        self.assertIn("ACTIVE_MODEL=top ACTIVE_EFFORT=high", self.run_duo("--mode", "setup"))
        config.write_text("[profiles.test]\nmodel = 'nested'\nmodel_reasoning_effort = 'low'\n")
        self.assertIn("ACTIVE_MODEL=<codex-default> ACTIVE_EFFORT=<codex-default>",
                      self.run_duo("--mode", "setup"))
        self.assertFalse(self.runs.exists())

    def test_schema_modes(self):
        cases = [
            ("exec", [], "0", True),
            ("resume", ["--session", "session-id"], "0", True),
            ("review", [], "0", False),
            ("exec", ["--no-schema"], "0", False),
            ("resume", [], "1", False),
        ]
        for mode, options, disabled, expected in cases:
            with self.subTest(mode=mode, options=options, disabled=disabled):
                os.environ["CODEX_DUO_NO_SCHEMA"] = disabled
                self.run_duo("--mode", mode, "--prompt-file", "../prompt", *options)
                args = (self.root / "args").read_text().splitlines()
                self.assertEqual(args[0], "exec")
                self.assertEqual(args.count("--output-schema"), int(expected))
                if expected:
                    self.assertEqual(args[args.index("--output-schema") + 1],
                                     str(SCRIPTS / "report.schema.json"))
                if mode == "resume":
                    self.assertIn("resume", args)
                    self.assertEqual(args[-2:], ["session-id" if options else "--last", "-"])
                if mode == "review":
                    self.assertIn("read-only", args)

    def test_initial_git_diff_and_custom_output(self):
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        (self.repo / "large.txt").write_text("abcd\n" * 20000)
        subprocess.run(["git", "add", "large.txt"], cwd=self.repo, check=True)
        self.run_duo("--prompt-file", "../prompt", "--out", "../custom/result.txt")
        run, = self.runs.iterdir()
        self.assertIn("A  large.txt", (run / "status.txt").read_text())
        self.assertEqual((run / "commands.txt").read_text().strip(), "$ echo done\nexit_code=0\ndone")
        diff = (run / "diff.patch").read_bytes()
        self.assertTrue(diff.startswith(b"diff --git"))
        self.assertEqual(diff[65536:], "\n… [diff truncated at 64 KB]\n".encode())
        output = self.root / "custom/result.txt"
        self.assertEqual(output.read_text(), "result\n")
        detail = dashboard.load_run_detail(run.name)
        self.assertEqual(detail["output"], "result\n")
        self.assertEqual(detail["status"], "ok")

    def test_run_ids(self):
        for name in ["20260101-120000-123", "a_b.1"]:
            self.assertRegex(name, dashboard.RUN_ID_RE)
        for name in ["", ".", "..", "../x", "a/b", "a b", "x\n"]:
            self.assertNotRegex(name, dashboard.RUN_ID_RE)

    def test_event_cache(self):
        path = self.root / "event"
        first = dashboard.parse_events_file(path)
        self.assertIs(first, dashboard.parse_events_file(path))
        stamp = path.stat().st_mtime_ns
        path.write_text(command_event("next"))
        os.utime(path, ns=(stamp + 2000000000,) * 2)
        updated = dashboard.parse_events_file(path)
        self.assertEqual(updated["events"][0]["output"], "next")
        stamp = path.stat().st_mtime_ns
        path.write_text(command_event("longer"))
        os.utime(path, ns=(stamp, stamp))
        self.assertEqual(dashboard.parse_events_file(path)["events"][0]["output"], "longer")

    def test_export_commands_keeps_tail(self):
        path = self.root / "event"
        tail = "x" * 1497 + "end"
        path.write_text(command_event("discard" + tail))
        text = subprocess.check_output(
            [sys.executable, SCRIPTS / "dashboard.py", "--export-commands", path], text=True,
        )
        self.assertEqual(text.strip(), "$ echo done\nexit_code=0\n… [earlier output omitted]\n" + tail)

    def test_interrupted_elapsed(self):
        meta = {"status": "running", "pid": 123, "started_at": 100}
        event = self.repo / "events.jsonl"
        event.touch()
        os.utime(event, (115, 115))
        with patch.object(dashboard, "is_pid_alive", return_value=False):
            summary = dashboard.load_run_summary(self.repo, meta)
        self.assertEqual(summary["status"], "interrupted")
        self.assertEqual(summary["finished_at"], 115)
        self.assertEqual(summary["elapsed_seconds"], 15)

    def make_run(self, name, started_at, status="ok"):
        run = self.runs / name
        run.mkdir(parents=True)
        (run / "meta.json").write_text(json.dumps({
            "status": status, "started_at": started_at, "pid": os.getpid(),
        }))
        return run

    def test_retention(self):
        now = int(time.time())
        expired = self.make_run("expired", now - 8 * 86400)
        recent = self.make_run("recent", now - 3 * 86400)
        active = self.make_run("active", now - 9 * 86400, "running")
        for value in ("0", "-1", "invalid"):
            os.environ["CODEX_DUO_RETENTION_DAYS"] = value
            self.assertEqual(len(dashboard.list_runs()), 3)
            self.assertTrue(expired.exists())
        del os.environ["CODEX_DUO_RETENTION_DAYS"]
        dashboard.list_runs()
        self.assertFalse(expired.exists())
        self.assertTrue(recent.exists())
        os.environ["CODEX_DUO_RETENTION_DAYS"] = "2"
        dashboard.list_runs()
        self.assertFalse(recent.exists())
        self.assertTrue(active.exists())

    def test_dashboard_sidecar(self):
        sidecar = SCRIPTS.parents[2] / "sidecars/dashboard"
        config = json.loads((sidecar / "sidecar.json").read_text())
        self.assertEqual(config["command"], "node")
        self.assertEqual(config["args"], ["main.mjs"])
        self.assertEqual(config["restart_policy"], "always")
        self.assertEqual(config["display_name"], "Codex Duo")
        self.assertTrue(config["description"].strip())
        self.assertIs(config["has_web_ui"], True)
        self.assertEqual(config["ui_config"]["views"], [{
            "path": "/", "entrypoint": "SIDECAR_UI_ENTRYPOINT_AUX_PANE", "title": "Codex Duo",
        }])
        if shutil.which("node"):
            subprocess.run(["node", "--check", sidecar / "main.mjs"], check=True)
        self.assertIn("window.sidecar?.conversationId", dashboard.HTML_PAGE)
        self.assertIn("window.sidecar?.fetch", dashboard.HTML_PAGE)

    def test_http(self):
        run = self.runs / "test-run"
        run.mkdir(parents=True)
        (run / "meta.json").write_text(json.dumps({
            "status": "ok", "mode": "review", "conversation_id": "conv-1",
        }))
        (run / "output.txt").write_text("review result")
        opener = build_opener(ProxyHandler({}))
        with dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                base = url + "/api"
                with opener.open(base + "/health", timeout=3) as response:
                    health = json.load(response)
                self.assertTrue(health["ok"])
                self.assertEqual(health["plugin"], dashboard.PLUGIN_ID)
                self.assertEqual(health["runs_dir"], str(self.runs))
                with patch.dict(os.environ, CODEX_DUO_PORT=str(server.server_port)):
                    self.assertIn(f"DASHBOARD_URL={url}", self.run_duo("--mode", "ui").splitlines())
                    os.environ["CODEX_DUO_CONVERSATION_ID"] = "conv-1"
                    self.assertIn(f"DASHBOARD_URL={url}/#conv=conv-1", self.run_duo("--mode", "ui").splitlines())
                with opener.open(base + "/runs", timeout=3) as response:
                    self.assertEqual(json.load(response)[0]["conversation_id"], "conv-1")
                with opener.open(base + "/runs/test-run", timeout=3) as response:
                    detail = json.load(response)
                self.assertEqual(detail["run_id"], run.name)
                self.assertEqual(detail["output"], "review result")
                with opener.open(base + "/run?id=test-run", timeout=3) as response:
                    self.assertEqual(json.load(response), detail)
                for run_id in ("..%2Ftest-run", "missing"):
                    with self.subTest(run_id=run_id):
                        with self.assertRaises(HTTPError) as error:
                            opener.open(base + "/run?id=" + run_id, timeout=3)
                        self.assertEqual(error.exception.code, 404)
                midnight = int(datetime.combine(date.today(), datetime.min.time()).timestamp())
                old = self.make_run("old", midnight - 1)
                self.assertEqual(dashboard.load_run_summary(old)["conversation_id"], "")
                today = self.make_run("today", midnight)
                active = self.make_run("active", midnight - 1, "running")
                with opener.open(base + "/runs/cleanup", data=b"", timeout=3) as response:
                    self.assertEqual(json.load(response), {"ok": True, "deleted": 1})
                self.assertFalse(old.exists())
                self.assertTrue(today.exists())
                self.assertTrue(active.exists())
                self.assertTrue(run.exists())
            finally:
                server.shutdown()
                thread.join()
