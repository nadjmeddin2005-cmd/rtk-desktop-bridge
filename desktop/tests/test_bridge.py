import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1] / "rtk_desktop_mcp.py"
spec = importlib.util.spec_from_file_location("rtk_desktop_mcp", BRIDGE)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class BridgeTests(unittest.TestCase):
    def test_tools_are_declared(self):
        names = {tool["name"] for tool in bridge.TOOLS}
        self.assertTrue({"rtk_run", "rtk_shell", "rtk_read", "rtk_search", "rtk_git", "rtk_npm", "rtk_pnpm", "rtk_cargo", "rtk_tree", "rtk_posthook_test"}.issubset(names))

    def test_initialize_and_tools_list(self):
        result = bridge._handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
        self.assertEqual(result["result"]["serverInfo"]["name"], "rtk-claude-desktop")
        tools = bridge._handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        self.assertGreaterEqual(len(tools["result"]["tools"]), 6)

    def test_no_shell_argument_splitting_for_rtk_run(self):
        # Validate the argument vector passed to subprocess, not the platform-
        # specific display string or a child process' console behavior. Windows
        # uses different quoting rules from POSIX, but argv must preserve the
        # final value as one argument on every platform.
        with tempfile.TemporaryDirectory() as folder:
            old_find = bridge._find_rtk
            old_run = bridge._run_process
            captured = {}
            try:
                bridge._find_rtk = lambda: None

                def fake_run(argv, cwd, timeout):
                    captured["argv"] = list(argv)
                    captured["cwd"] = cwd
                    captured["timeout"] = timeout
                    return 0, repr(argv[-1]), "", 1

                bridge._run_process = fake_run
                result = bridge._exec_program(
                    sys.executable,
                    ["-c", "import sys; print(repr(sys.argv[1]))", "hello world"],
                    folder,
                    10,
                    False,
                    10000,
                )
            finally:
                bridge._find_rtk = old_find
                bridge._run_process = old_run

        self.assertEqual(captured["argv"][-1], "hello world")
        self.assertEqual(captured["argv"], [
            sys.executable,
            "-c",
            "import sys; print(repr(sys.argv[1]))",
            "hello world",
        ])
        self.assertIn("'hello world'", result)
        self.assertNotIn("exit ", result)


    def test_windows_executable_suffixes_use_native_rtk_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            old_find = bridge._find_rtk
            old_run = bridge._run_process
            calls = []
            try:
                bridge._find_rtk = lambda: "C:/tools/rtk.exe"
                def fake_run(argv, cwd, timeout):
                    calls.append(argv)
                    return 0, "ok", "", 1
                bridge._run_process = fake_run
                bridge._exec_program("C:/Program Files/Git/bin/git.exe", ["status"], folder, 10, True, 10000)
                bridge._exec_program("npm.cmd", ["run", "build"], folder, 10, True, 10000)
            finally:
                bridge._find_rtk = old_find
                bridge._run_process = old_run
        self.assertEqual(calls[0], ["C:/tools/rtk.exe", "git", "status"])
        self.assertEqual(calls[1], ["C:/tools/rtk.exe", "npm", "run", "build"])

    def test_fidelity_sensitive_git_commands_bypass_rtk_compactor(self):
        old_raw = bridge._run_raw_git
        old_rtk = bridge._run_rtk
        captured = {}
        try:
            bridge._run_raw_git = lambda args, cwd: captured.update({"args": args, "cwd": cwd}) or "raw git"
            bridge._run_rtk = lambda *a, **k: (_ for _ in ()).throw(AssertionError("lossy RTK Git formatter must be bypassed"))
            result = bridge._dispatch_tool("rtk_git", {"args": ["diff", "HEAD~1"], "cwd": "."})
            self.assertEqual(result, "raw git")
            self.assertEqual(captured["args"], ["diff", "HEAD~1"])
            self.assertEqual(captured["cwd"], ".")
            result = bridge._dispatch_tool("rtk_git", {"args": ["branch", "-a"], "cwd": "."})
            self.assertEqual(result, "raw git")
            self.assertEqual(captured["args"], ["branch", "-a"])
        finally:
            bridge._run_raw_git = old_raw
            bridge._run_rtk = old_rtk

    def test_safe_git_status_keeps_rtk_native_adapter(self):
        old_rtk = bridge._run_rtk
        captured = {}
        try:
            bridge._run_rtk = lambda args, cwd=None, timeout=bridge.DEFAULT_TIMEOUT: captured.update({"args": args, "cwd": cwd}) or "rtk status"
            result = bridge._dispatch_tool("rtk_git", {"args": ["status", "--short"], "cwd": "."})
        finally:
            bridge._run_rtk = old_rtk
        self.assertEqual(result, "rtk status")
        self.assertEqual(captured["args"], ["git", "status", "--short"])

    def test_dedicated_npm_tool_routes_to_rtk_native_command(self):
        old_run = bridge._run_rtk
        captured = {}
        try:
            def fake_run(args, cwd=None, timeout=bridge.DEFAULT_TIMEOUT):
                captured["args"] = args
                captured["cwd"] = cwd
                return "ok"
            bridge._run_rtk = fake_run
            result = bridge._call_tool("rtk_npm", {"args": ["run", "build"], "cwd": "."})
        finally:
            bridge._run_rtk = old_run
        self.assertEqual(result, "ok")
        self.assertEqual(captured["args"], ["npm", "run", "build"])
        self.assertEqual(captured["cwd"], ".")

    def test_default_working_directory_is_user_home(self):
        self.assertEqual(bridge._working_directory(None), str(Path.home().resolve()))

    def test_read_preserves_paths_and_disambiguates_leading_dash(self):
        old_run = bridge._run_rtk
        captured = {}
        try:
            def fake_run(args, cwd=None, timeout=bridge.DEFAULT_TIMEOUT):
                captured["args"] = args
                captured["cwd"] = cwd
                return "ok"
            bridge._run_rtk = fake_run
            result = bridge._call_tool("rtk_read", {
                "paths": ["folder with spaces/file.txt", "-literal-name.txt"],
                "level": "none",
                "line_numbers": True,
            })
        finally:
            bridge._run_rtk = old_run
        self.assertEqual(result, "ok")
        self.assertEqual(captured["args"], [
            "read", "--level", "none", "--line-numbers", "--",
            "folder with spaces/file.txt", "-literal-name.txt",
        ])

    def test_fallback_normalizer_is_conservative(self):
        raw = "\x1b[32mOK\x1b[0m\r\nwarning\nwarning\n\n\nlast"
        clean = bridge._fallback_normalize(raw)
        self.assertNotIn("\x1b", clean)
        self.assertEqual(clean.count("warning"), 1)
        self.assertIn("last", clean)

    def test_invalid_cwd_is_rejected(self):
        with self.assertRaises(ValueError):
            bridge._working_directory("Z:/a/path/that/should/not/exist")

    def test_python_tree_fallback_respects_depth_and_noise_dirs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "src").mkdir()
            (root / "src" / "main.py").write_text("print('ok')", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "huge.js").write_text("ignored", encoding="utf-8")
            (root / ".hidden").write_text("hidden", encoding="utf-8")
            result = bridge._python_tree(folder, ["-L", "2"])
        self.assertIn("src/", result)
        self.assertIn("main.py", result)
        self.assertNotIn("node_modules", result)
        self.assertNotIn(".hidden", result)

    def test_python_tree_all_shows_hidden_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".github").mkdir()
            (root / ".github" / "config.yml").write_text("x", encoding="utf-8")
            result = bridge._python_tree(folder, ["-L", "2", "-a"])
        self.assertIn(".github/", result)
        self.assertIn("config.yml", result)

    def test_python_search_fallback_regex_case_and_noise_exclusions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "src").mkdir()
            (root / "src" / "sample.py").write_text("Rtk_Desktop_Mcp\nother\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "sample.py").write_text("rtk_desktop_mcp\n", encoding="utf-8")
            result = bridge._python_search("rtk_desktop_mcp", ["."], ["-i", "--glob", "*.py"], folder)
        self.assertIn("src/sample.py\n  1: Rtk_Desktop_Mcp", result)
        self.assertNotIn("node_modules", result)
        self.assertIn("Matches: 1", result)

    def test_search_dispatch_uses_python_fallback_without_rg(self):
        old_which = bridge.shutil.which
        old_run = bridge._run_rtk
        old_search = bridge._python_search
        captured = {}
        try:
            bridge.shutil.which = lambda name: None if name in ("rg", "rg.exe") else old_which(name)
            bridge._python_search = lambda pattern, paths, extra, cwd: captured.update({"pattern": pattern, "paths": paths, "extra": extra, "cwd": cwd}) or "fallback"
            bridge._run_rtk = lambda *a, **k: (_ for _ in ()).throw(AssertionError("RTK should not be called without rg"))
            result = bridge._call_tool("rtk_search", {"pattern": "needle", "paths": ["src"], "args": ["-i"], "cwd": "."})
        finally:
            bridge.shutil.which = old_which
            bridge._run_rtk = old_run
            bridge._python_search = old_search
        self.assertEqual(result, "fallback")
        self.assertEqual(captured["pattern"], "needle")
        self.assertEqual(captured["paths"], ["src"])
        self.assertEqual(captured["extra"], ["-i"])

    def test_posthook_diagnostic_reports_real_adapter_result(self):
        old_posthook = bridge._rtk_posthook
        captured = {}
        try:
            def fake_posthook(command, stdout_text, stderr_text, exit_code, duration_ms):
                captured["command"] = command
                captured["input"] = stdout_text
                return "RTK_POSTHOOK_DIAGNOSTIC_REPEAT_LINE\n[x400]\nRTK_POSTHOOK_DIAGNOSTIC_TAIL\n", "", "RTK rtk:posthook pipeline"
            bridge._rtk_posthook = fake_posthook
            result = bridge._call_tool("rtk_posthook_test", {})
        finally:
            bridge._rtk_posthook = old_posthook
        self.assertEqual(captured["input"].count("RTK_POSTHOOK_DIAGNOSTIC_REPEAT_LINE"), 400)
        self.assertIn("Compression test: PASS", result)
        self.assertIn("RTK rtk:posthook pipeline", result)
        self.assertIn("Character reduction:", result)

    def test_tree_dispatch_uses_windows_fallback(self):
        original_name = bridge.os.name
        old_tree = bridge._python_tree
        old_rtk = bridge._run_rtk
        captured = {}
        try:
            bridge.os.name = "nt"
            bridge._python_tree = lambda cwd, args: captured.update({"cwd": cwd, "args": args}) or "windows tree fallback"
            bridge._run_rtk = lambda *a, **k: (_ for _ in ()).throw(AssertionError("native RTK tree should be bypassed on Windows"))
            result = bridge._call_tool("rtk_tree", {"args": ["-L", "2"], "cwd": "."})
        finally:
            bridge.os.name = original_name
            bridge._python_tree = old_tree
            bridge._run_rtk = old_rtk
        self.assertEqual(result, "windows tree fallback")
        self.assertEqual(captured["args"], ["-L", "2"])

    def test_status_relabels_claude_code_hook_hint_as_not_required(self):
        result = bridge._desktop_validation_text("pipeline: ok\nhook needed: PostToolUse hook missing — your pipeline has rules there; run `rtk init -g` so Claude Code sends those tool calls to rtk")
        self.assertIn("Claude Code-only hook hint", result)
        self.assertIn("Not required for Claude Desktop MCP", result)
        self.assertNotIn("run `rtk init -g`", result)

    def test_stdio_jsonrpc_smoke(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        proc = subprocess.run([sys.executable, str(BRIDGE)], input="\n".join(json.dumps(x) for x in requests) + "\n", text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([item["id"] for item in responses], [1, 2])


if __name__ == "__main__":
    unittest.main()
