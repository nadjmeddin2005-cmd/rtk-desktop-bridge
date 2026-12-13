import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rtk_desktop_mcp as bridge


class TokenSaverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        patcher = mock.patch.object(bridge, "RTK_HOME", self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_read_range_returns_only_requested_lines(self):
        (self.home / "a.txt").write_bytes(b"".join(b"line %d\r\n" % i for i in range(1, 101)))
        out = bridge._call_tool("rtk_read", {"paths": ["a.txt"], "cwd": str(self.home), "from": 40, "lines": 3})
        self.assertEqual(out, "[a.txt: lines 40-42 of 100]\nline 40\nline 41\nline 42")

    def test_success_has_no_header_and_failure_shows_exit_code(self):
        ok = bridge._render_result("p", "cmd", 0, "hello", "", 5, "RTK", 1000)
        self.assertEqual(ok, "hello")
        bad = bridge._render_result("p", "cmd", 2, "", "boom", 5, "RTK", 1000)
        self.assertEqual(bad, "exit 2\nSTDERR\nboom")

    def test_truncated_output_can_be_recovered_exactly(self):
        text = "".join(f"row {i}\n" for i in range(2000))
        out, truncated = bridge._truncate(text, 1000)
        self.assertTrue(truncated)
        first, last = map(int, re.search(r"lines (\d+)-(\d+) omitted", out).groups())
        path = Path(re.search(r"Full output: (.+?) \(rtk_read", out).group(1))
        self.assertEqual(path.read_text(encoding="utf-8"), text)
        head, rest = out.split("\n[truncated:", 1)
        tail = rest.split("]\n", 1)[1]
        omitted = "".join(text.splitlines(True)[first - 1:last])
        self.assertEqual(head + omitted + tail, text)



class ToolListAndSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        patcher = mock.patch.object(bridge, "RTK_HOME", self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_shortcut_tools_are_unlisted_unless_diagnostics(self):
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_DIAGNOSTICS": ""}):
            names = {t["name"] for t in bridge._listed_tools()}
        self.assertIn("rtk_status", names)
        self.assertFalse(names & bridge.UNLISTED_TOOLS)

    def test_search_counts_the_rest_and_clips_around_the_match(self):
        (self.home / "a.txt").write_text(("x" * 500 + "needle\n") * 60, encoding="utf-8")
        out = bridge._python_search("needle", ["a.txt"], [], str(self.home))
        self.assertIn("Matches: 60", out)
        self.assertIn("[10 more not shown", out)
        self.assertIn("needle", out.splitlines()[3])
        self.assertLess(len(out.splitlines()[3]), 220)

    def test_log_holds_sizes_only(self):
        (self.home / "secret.txt").write_text("top-secret\n", encoding="utf-8")
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_LOG": "1"}):
            bridge._call_tool("rtk_read", {"paths": ["secret.txt"], "cwd": str(self.home), "from": 1})
        log = (self.home / "usage.jsonl").read_text(encoding="utf-8")
        self.assertIn('"tool": "rtk_read"', log)
        self.assertNotIn("secret", log)


if __name__ == "__main__":
    unittest.main()
