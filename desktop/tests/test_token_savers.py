import json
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


class FailClosedAndStatsTests(unittest.TestCase):
    """Safeguards borrowed from the Caveman Engine: size gate and accounting."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        patcher = mock.patch.object(bridge, "RTK_HOME", self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_token_estimate_counts_bytes_not_characters(self):
        self.assertEqual(bridge._estimated_tokens(""), 0)
        self.assertEqual(bridge._estimated_tokens("abcd"), 1)
        self.assertEqual(bridge._estimated_tokens("\u00e9" * 8), 4)

    def test_equal_or_larger_compressed_output_is_rejected(self):
        original = "short output\n"
        self.assertEqual(bridge._keep_smaller(original, "", original, ""), (original, ""))
        bigger = original + "annotation line\n" * 40
        self.assertEqual(bridge._keep_smaller(original, "", bigger, ""), (original, ""))

    def test_smaller_compressed_output_is_kept(self):
        original = "row\n" * 200
        compact = "row\n" * 5 + "... 195 rows ...\n"
        self.assertEqual(bridge._keep_smaller(original, "", compact, ""), (compact, ""))

    def test_command_keeps_original_when_posthook_output_is_larger(self):
        original = "line\n" * 50
        grown = original + "annotation\n" * 300
        with mock.patch.object(bridge, "_find_rtk", return_value=None), \
             mock.patch.object(bridge, "_run_process", return_value=(0, original, "", 1)), \
             mock.patch.object(bridge, "_rtk_posthook", return_value=(grown, "", "RTK")):
            out = bridge._call_tool(
                "rtk_run", {"program": "customtool", "args": [], "cwd": str(self.home),
                            "max_output_chars": 100000})
        self.assertEqual(out, original)

    def test_empty_compressed_output_is_rejected(self):
        original = "real output\n" * 20
        self.assertEqual(bridge._keep_smaller(original, "", "", ""), (original, ""))

    def test_fallback_normalizer_keeps_lines_with_double_carriage_return(self):
        out = bridge._fallback_normalize("line 1\r\r\nline 2\r\r\n")
        self.assertEqual(out, "line 1\nline 2")

    def test_stats_counts_call_cost_and_recall(self):
        (self.home / "usage.jsonl").write_text(
            '{"time": 1, "tool": "rtk_shell", "raw_chars": 400, "returned_chars": 160, '
            '"tokens_before": 100, "tokens_after": 40, "tokens_call": 10, "tokens_recall": 0, '
            '"omitted_chars": 0, "kind": "work", "measured_by": "posthook", "basis": "inferred"}\n'
            '{"time": 2, "tool": "rtk_read", "raw_chars": 200, "returned_chars": 200, '
            '"tokens_before": null, "tokens_after": 50, "tokens_call": 5, "tokens_recall": 50, '
            '"omitted_chars": 0, "kind": "recall", "measured_by": "direct", "basis": "inferred"}\n',
            encoding="utf-8",
        )
        out = bridge._call_tool("rtk_stats", {})
        self.assertIn("Calls logged: 2 (work 1, recall 1)", out)
        self.assertIn("Measured calls (bridge saw both sides): 1", out)
        self.assertIn("Compression saving: 60 (60.00%)", out)
        self.assertIn("Tool-call arguments (all calls): 15", out)
        self.assertIn("Recall reads (re-reading omitted output): 50", out)
        self.assertIn("Net saving after overhead: -5 (-5.00%)", out)
        self.assertIn("inferred", out)

    def test_call_cost_is_logged_for_every_call(self):
        (self.home / "a.txt").write_text("x\n", encoding="utf-8")
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_LOG": "1"}):
            bridge._call_tool("rtk_read", {"paths": ["a.txt"], "cwd": str(self.home), "from": 1})
        entry = json.loads((self.home / "usage.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertGreater(entry["tokens_call"], 0)
        self.assertEqual(entry["kind"], "work")
        self.assertEqual(entry["measured_by"], "direct")

    def test_reading_omitted_output_back_is_logged_as_recall(self):
        recall = self.home / "recall"
        recall.mkdir()
        (recall / "abc.txt").write_text("".join(f"row {i}\n" for i in range(50)), encoding="utf-8")
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_LOG": "1"}):
            bridge._call_tool("rtk_read", {"paths": [str(recall / "abc.txt")], "from": 1, "lines": 50})
        entry = json.loads((self.home / "usage.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(entry["kind"], "recall")
        self.assertGreater(entry["tokens_recall"], 0)
        self.assertIsNone(entry["tokens_before"])

    def test_truncation_records_omitted_characters(self):
        text = "".join(f"row {i}\n" for i in range(2000))
        bridge._call_stats["omitted_chars"] = 0
        bridge._truncate(text, 1000)
        self.assertGreater(bridge._call_stats["omitted_chars"], 0)

    def test_posthook_test_is_listed(self):
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_DIAGNOSTICS": ""}):
            names = {t["name"] for t in bridge._listed_tools()}
        self.assertIn("rtk_posthook_test", names)

    def test_stats_without_log_says_so(self):
        out = bridge._call_tool("rtk_stats", {})
        self.assertIn("No usage log yet", out)

    def test_usage_log_records_inferred_token_fields(self):
        (self.home / "a.txt").write_text("x\n", encoding="utf-8")
        with mock.patch.dict(bridge.os.environ, {"RTK_DESKTOP_LOG": "1"}):
            bridge._call_tool("rtk_read", {"paths": ["a.txt"], "cwd": str(self.home), "from": 1})
        entry = json.loads((self.home / "usage.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(entry["basis"], "inferred")
        self.assertIn("tokens_after", entry)


if __name__ == "__main__":
    unittest.main()
