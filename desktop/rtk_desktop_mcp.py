#!/usr/bin/env python3
"""RTK bridge for Claude Desktop over MCP stdio (Python standard library only)."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import locale
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SERVER_NAME = "rtk-claude-desktop"
SERVER_VERSION = "1.3.1"
MAX_EVENT_BYTES = 64 * 1024 * 1024
DEFAULT_TIMEOUT = 120
MAX_TIMEOUT = 900
DEFAULT_OUTPUT_CHARS = 20_000
READ_OUTPUT_CHARS = 60_000
MAX_SAVED_OUTPUTS = 50
MAX_LOG_BYTES = 1024 * 1024
DEFAULT_SEARCH_RESULTS = 50
SEARCH_LINE_CHARS = 200
# Still callable, but not advertised: npm/pnpm/cargo are covered by rtk_run.
# RTK_DESKTOP_DIAGNOSTICS=1 lists them too. rtk_posthook_test stays listed because
# the savings check in the README asks Claude to call it.
UNLISTED_TOOLS = {"rtk_npm", "rtk_pnpm", "rtk_cargo"}
_raw_chars: list[int] = []
_raw_tokens: list[int] = []
# Per-call accounting. Token figures are inferred estimates, never provider billing.
# tokens_call: the arguments the model wrote. tokens_recall: tokens spent reading
# omitted output back. measured_by: which path produced the result.
_call_stats: dict[str, Any] = {
    "raw_chars": 0, "tokens_before": None, "tokens_after": None,
    "tokens_call": 0, "tokens_recall": 0, "omitted_chars": 0,
    "kind": "work", "measured_by": "direct",
}
MAX_OUTPUT_CHARS = 1_000_000
ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")

HERE = Path(__file__).resolve().parent
RTK_HOME = Path(os.environ.get("RTK_DESKTOP_HOME", str(HERE))).resolve()
RTK_BIN_ENV = os.environ.get("RTK_BIN", "").strip()

# These are actual top-level RTK commands from this repository's CLI.
# A match is invoked as: <rtk executable> <mapped command> <original argv...>
RTK_COMMANDS = {
    "ls": "ls", "tree": "tree", "git": "git", "gh": "gh", "glab": "glab",
    "aws": "aws", "psql": "psql", "pnpm": "pnpm", "pytest": "pytest",
    "ruff": "ruff", "mypy": "mypy", "php": "php", "phpunit": "phpunit",
    "phpstan": "phpstan", "pest": "pest", "paratest": "paratest", "ecs": "ecs",
    "pint": "pint", "phpt": "phpt", "rake": "rake", "rubocop": "rubocop",
    "rspec": "rspec", "pip": "pip", "uv": "uv", "go": "go", "sbt": "sbt",
    "golangci-lint": "golangci-lint", "gradlew": "gradlew", "mvn": "mvn",
    "mvnd": "mvnd", "dotnet": "dotnet", "docker": "docker", "kubectl": "kubectl",
    "oc": "oc", "grep": "grep", "rg": "rg", "ast-grep": "ast-grep",
    "find": "find", "wget": "wget", "wc": "wc", "jest": "jest", "vitest": "vitest",
    "ctest": "ctest", "prisma": "prisma", "tsc": "tsc", "next": "next", "nix": "nix",
    "ng": "ng", "prettier": "prettier", "playwright": "playwright", "cargo": "cargo",
    "npm": "npm", "npx": "npx", "bun": "bun", "bunx": "bunx", "deno": "deno",
    "curl": "curl", "sqlfluff": "sqlfluff",
}

TOOLS = [
    {
        "name": "rtk_run",
        "description": (
            "Run one executable with an argv array (never shell-splits arguments). "
            "Prefer this over a normal terminal for Git, npm/pnpm, Cargo, tests, "
            "linters, Docker, Kubernetes, and other supported RTK commands. "
            "RTK's native filters are used when available; other programs run normally "
            "and their output is passed through RTK's post-tool compression pipeline. "
            "Use cwd for the project directory. Does not invoke a shell, pipes, redirects, "
            "or command chaining."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "program": {"type": "string", "description": "Executable name or full path, e.g. git, npm, python."},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Arguments as separate strings; preserve spaces inside one argument."},
                "cwd": {"type": "string", "description": "Project working directory. Defaults to the current user's home directory."},
                "timeout_sec": {"type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT, "default": DEFAULT_TIMEOUT},
                "prefer_rtk": {"type": "boolean", "default": True, "description": "Use the RTK-specific CLI adapter when this executable is supported."},
                "max_output_chars": {"type": "integer", "minimum": 1000, "maximum": MAX_OUTPUT_CHARS, "default": DEFAULT_OUTPUT_CHARS},
            },
            "required": ["program"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_shell",
        "description": (
            "Run a shell command through PowerShell on Windows (or bash on Unix), then "
            "compress its stdout/stderr with RTK's rtk:posthook pipeline. Use for shell "
            "syntax such as pipes, redirects, &&, loops, and command chaining. For a single "
            "program invocation, prefer rtk_run because its argv handling is safer. "
            "The command runs with the current user's permissions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Complete shell command."},
                "cwd": {"type": "string", "description": "Working directory."},
                "shell": {"type": "string", "enum": ["auto", "powershell", "cmd", "bash"], "default": "auto"},
                "timeout_sec": {"type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT, "default": DEFAULT_TIMEOUT},
                "max_output_chars": {"type": "integer", "minimum": 1000, "maximum": MAX_OUTPUT_CHARS, "default": DEFAULT_OUTPUT_CHARS},
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_read",
        "description": "Read one or more text files through RTK's native read filter. Use full/default content for source code; choose minimal/aggressive only when a structural preview is enough. For large files, find the line with rtk_search, then read only that part with from/lines (raw text, level is ignored).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "level": {"type": "string", "enum": ["none", "minimal", "aggressive"], "default": "none"},
                "cwd": {"type": "string"},
                "line_numbers": {"type": "boolean", "default": False},
                "from": {"type": "integer", "minimum": 1, "description": "First line to read."},
                "lines": {"type": "integer", "minimum": 1, "description": "Number of lines (default 200 when from is set)."},
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_search",
        "description": "Search project files using RTK's compact grep/ripgrep output when rg is installed. If rg is unavailable, uses a built-in Python search fallback (regex by default; supports -i, -F, --hidden, --no-ignore, and --glob/-g). Pass the pattern and optional paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "minimum": 1, "maximum": 500, "description": "Python fallback only: matches to show (default 50)."},
                "pattern": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Additional grep/rg arguments, e.g. ['-i','--glob','*.rs']."},
                "engine": {"type": "string", "enum": ["rg", "grep"], "default": "rg"},
                "cwd": {"type": "string"},
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_npm",
        "description": "Run npm through RTK's native compact npm adapter. Pass npm arguments as separate strings, e.g. ['run','build'] or ['install'].",
        "inputSchema": {
            "type": "object",
            "properties": {"args": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"}},
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_pnpm",
        "description": "Run pnpm through RTK's native compact pnpm adapter. Pass pnpm arguments as separate strings.",
        "inputSchema": {
            "type": "object",
            "properties": {"args": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"}},
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_cargo",
        "description": "Run Cargo through RTK's native compact Cargo adapter. Pass Cargo arguments as separate strings, e.g. ['test','--workspace']. ",
        "inputSchema": {
            "type": "object",
            "properties": {"args": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"}},
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_git",
        "description": "Run Git through RTK's native compact Git adapter. Examples: ['status'], ['log','-8'], ['diff','--stat'], ['show','HEAD'].",
        "inputSchema": {
            "type": "object",
            "properties": {
                "args": {"type": "array", "items": {"type": "string"}},
                "cwd": {"type": "string"},
            },
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_tree",
        "description": "Show a compact directory tree. On Windows, uses a built-in safe tree renderer because RTK's upstream tree adapter passes Unix -I syntax to the Windows tree command. Supports -L/--level, -a/--all, -I/--ignore and -d.",
        "inputSchema": {
            "type": "object",
            "properties": {"args": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"}},
            "required": ["args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rtk_stats",
        "description": (
            "Report local usage totals from usage.jsonl: calls, estimated tokens before "
            "and after RTK compression, the tokens spent on tool-call arguments, the "
            "tokens spent reading omitted output back, and the net saving. All token "
            "figures are inferred estimates, not provider billing."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rtk_status",
        "description": "Show the configured RTK executable/version and validate the isolated Claude Desktop compression pipeline.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rtk_posthook_test",
        "description": "Run a safe synthetic compression test through RTK's real rtk:posthook adapter. Generates 400 identical sample lines in memory (does not run a shell command or modify project files) and reports exact character/byte counts before and after. Character reduction is not an exact token-savings measurement.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _stderr(message: str) -> None:
    print(f"[{SERVER_NAME}] {message}", file=sys.stderr, flush=True)


def _find_rtk() -> str | None:
    candidates: list[str] = []
    if RTK_BIN_ENV:
        candidates.append(RTK_BIN_ENV)
    candidates.extend(["rtk.exe", "rtk"])
    for candidate in candidates:
        if os.path.isabs(candidate) or os.path.sep in candidate or (os.path.altsep and os.path.altsep in candidate):
            if Path(candidate).is_file():
                return str(Path(candidate).resolve())
        else:
            found = shutil.which(candidate)
            if found:
                return found
    return None


def _working_directory(value: Any) -> str:
    raw = str(value) if value else str(Path.home())
    path = Path(raw).expanduser()
    if not path.is_dir():
        raise ValueError(f"Working directory does not exist or is not a directory: {path}")
    return str(path.resolve())


def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


def _estimated_tokens(text: str) -> int:
    """Offline token estimate: (UTF-8 bytes + 3) // 4.

    The same rough rule the Caveman Engine uses for line budgeting. It is a local
    estimate, not a provider count, and every report that uses it says so.
    """
    return (len(text.encode("utf-8", "replace")) + 3) // 4


def _record_tokens(before: int | None, after: int | None) -> None:
    _call_stats["tokens_before"] = before
    _call_stats["tokens_after"] = after


def _keep_smaller(original_stdout: str, original_stderr: str,
                  new_stdout: str, new_stderr: str) -> tuple[str, str]:
    """Accept compression only when it lowers the estimated token count.

    Borrowed from the Caveman Engine's fail-closed rule: a lossy result is
    emitted only when it is smaller. Equal or larger results return the original
    bytes unchanged, so a transform can never cost the reader tokens.
    """
    _call_stats["measured_by"] = "posthook"
    before = _estimated_tokens(original_stdout + original_stderr)
    after = _estimated_tokens(new_stdout + new_stderr)
    # A transform that erases all content is never an acceptable result.
    if not (new_stdout + new_stderr).strip() and (original_stdout + original_stderr).strip():
        _record_tokens(before, before)
        return original_stdout, original_stderr
    if after >= before:
        _record_tokens(before, before)
        return original_stdout, original_stderr
    _record_tokens(before, after)
    return new_stdout, new_stderr


def _decode(data: bytes) -> str:
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        encoding = locale.getpreferredencoding(False) or "utf-8"
        try:
            return data.decode(encoding, errors="replace")
        except LookupError:
            return data.decode("utf-8", errors="replace")


def _save_full_output(text: str) -> Path | None:
    """Keep the untruncated text on disk so that any part of it can be read back."""
    try:
        folder = RTK_HOME / "recall"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16] + ".txt")
        path.write_bytes(text.encode("utf-8", "replace"))
        saved = sorted(folder.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in saved[MAX_SAVED_OUTPUTS:]:
            if old != path:
                old.unlink(missing_ok=True)
        return path
    except OSError as exc:
        _stderr(f"could not save full output; returning it untruncated: {exc}")
        return None


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    path = _save_full_output(text)
    if path is None:
        return text, False
    keep_head = int(limit * 0.70)
    keep_tail = limit - keep_head
    head, tail = text[:keep_head], text[-keep_tail:]
    # Cut at line boundaries where possible, so the omitted range is exact.
    if "\n" in head:
        head = head[:head.rindex("\n") + 1]
    if "\n" in tail[:-1]:
        tail = tail[tail.index("\n") + 1:]
    first = head.count("\n") + 1
    last = text[:len(text) - len(tail)].count("\n")
    where = f"lines {first}-{last}" if last >= first and head.endswith("\n") else "middle of a long line"
    marker = (f"\n[truncated: {where} omitted. Full output: {path} "
              "(rtk_read with from/lines, or rtk_search)]\n")
    # Remember how much text the model did not receive, so the log can show it.
    _call_stats["omitted_chars"] = int(_call_stats.get("omitted_chars") or 0) + (
        len(text) - len(head) - len(tail))
    return head + marker + tail, True


def _read_range(paths: list[str], cwd_arg: Any, start: Any, count: Any, numbered: bool) -> str:
    cwd = Path(_working_directory(cwd_arg))
    first = _bounded_int(start, 1, 1, 10**9)
    wanted = _bounded_int(count, 200, 1, 100_000)
    sections: list[str] = []
    for raw in paths:
        path = Path(raw).expanduser()
        path = path if path.is_absolute() else cwd / path
        picked: list[str] = []
        total = 0
        with path.open("rb") as stream:
            for total, line in enumerate(stream, 1):
                if first <= total < first + wanted:
                    value = _decode(line).rstrip("\r\n")
                    picked.append(f"{total}:{value}" if numbered else value)
        shown = f"lines {first}-{first + len(picked) - 1}" if picked else "no lines in range"
        sections.append("\n".join([f"[{raw}: {shown} of {total}]", *picked]))
    return _truncate("\n".join(sections), READ_OUTPUT_CHARS)[0]


def _fallback_normalize(text: str) -> str:
    """Conservative safety net only when the RTK posthook adapter is unavailable."""
    text = ANSI_RE.sub("", text)
    # Terminal progress redraws use carriage returns; retain the final rendered line.
    # Strip trailing CRs first: CRLF output read through a text stream can leave
    # "\r\r\n", whose split("\r") tail is empty and would blank every line.
    if "\r" in text:
        text = "\n".join(segment.rstrip("\r").split("\r")[-1] for segment in text.split("\n"))
    output: list[str] = []
    previous: str | None = None
    blank = False
    for line in text.splitlines():
        current = line.rstrip()
        if not current:
            if not blank:
                output.append("")
            blank = True
            previous = None
            continue
        blank = False
        if current == previous:
            continue
        output.append(current)
        previous = current
    return "\n".join(output).strip("\n")


def _rtk_posthook(command: str, stdout_text: str, stderr_text: str, exit_code: int, duration_ms: int) -> tuple[str, str, str]:
    rtk = _find_rtk()
    if not rtk:
        combined = _fallback_normalize(stdout_text)
        return combined, _fallback_normalize(stderr_text), "local fallback normalizer (RTK executable not found)"

    event = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": stdout_text, "stderr": stderr_text, "exit_code": exit_code},
        "duration_ms": duration_ms,
    }
    env = os.environ.copy()
    # Keep this bridge pipeline isolated from the user's normal RTK config and
    # from the active project's .rtk/pipeline.toml.
    config_dir = RTK_HOME / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    env["RTK_CONFIG_DIR"] = str(config_dir)
    try:
        completed = subprocess.run(
            [rtk, "_desktop-posthook"],
            input=json.dumps(event, ensure_ascii=False).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(RTK_HOME),
            env=env,
            timeout=30,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            payload = json.loads(_decode(completed.stdout))
            updated = payload.get("hookSpecificOutput", {}).get("updatedToolOutput", {})
            new_stdout = updated.get("stdout", stdout_text)
            new_stderr = updated.get("stderr", stderr_text)
            if isinstance(new_stdout, str) and isinstance(new_stderr, str):
                return new_stdout, new_stderr, "RTK rtk:posthook pipeline"
        if completed.returncode != 0 and b"_desktop-posthook" in completed.stderr:
            # Older installed RTK binary: do not fail the user's command.
            _stderr("installed rtk binary lacks _desktop-posthook; rebuild RTK from this source tree")
            return _fallback_normalize(stdout_text), _fallback_normalize(stderr_text), "local fallback normalizer (rebuild RTK to enable engine posthook)"
        # Empty output is RTK's documented passthrough result, not an error.
        return stdout_text, stderr_text, "RTK posthook (no smaller transform applied)"
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, AttributeError, TypeError) as exc:
        _stderr(f"RTK posthook unavailable; preserving output: {exc}")
        return stdout_text, stderr_text, "passthrough (RTK posthook failed open)"


def _run_process(argv: list[str], cwd: str, timeout: int) -> tuple[int, str, str, int]:
    start = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        duration_ms = int((time.monotonic() - start) * 1000)
        stdout_text, stderr_text = _decode(completed.stdout), _decode(completed.stderr)
        _raw_chars.append(len(stdout_text) + len(stderr_text))
        _raw_tokens.append(_estimated_tokens(stdout_text + stderr_text))
        return completed.returncode, stdout_text, stderr_text, duration_ms
    except subprocess.TimeoutExpired as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        out = _decode(exc.stdout or b"")
        err = _decode(exc.stderr or b"")
        message = f"\nRTK Desktop Bridge: process timed out after {timeout} seconds."
        return 124, out, err + message, duration_ms
    except FileNotFoundError as exc:
        return 127, "", f"Executable not found: {argv[0]} ({exc})", int((time.monotonic() - start) * 1000)
    except OSError as exc:
        return 126, "", f"Could not start process: {exc}", int((time.monotonic() - start) * 1000)


def _listed_tools() -> list[dict[str, Any]]:
    if os.environ.get("RTK_DESKTOP_DIAGNOSTICS") == "1":
        return TOOLS
    return [tool for tool in TOOLS if tool["name"] not in UNLISTED_TOOLS]


def _log_usage(tool: str, raw_chars: int | None, returned_chars: int,
               tokens_before: int | None = None, tokens_after: int | None = None,
               tokens_call: int = 0, tokens_recall: int = 0, omitted_chars: int = 0,
               kind: str = "work", measured_by: str = "direct") -> None:
    """Sizes only: no commands, paths or content. RTK_DESKTOP_LOG=0 turns it off."""
    if os.environ.get("RTK_DESKTOP_LOG") == "0":
        return
    try:
        path = RTK_HOME / "usage.jsonl"
        if path.is_file() and path.stat().st_size > MAX_LOG_BYTES:
            path.replace(path.with_name("usage.jsonl.1"))
        entry = {
            "time": int(time.time()),
            "tool": tool,
            "raw_chars": raw_chars,
            "returned_chars": returned_chars,
            "tokens_before": tokens_before,
            "tokens_after": tokens_after,
            "tokens_call": tokens_call,
            "tokens_recall": tokens_recall,
            "omitted_chars": omitted_chars,
            "kind": kind,
            "measured_by": measured_by,
            "basis": "inferred",
        }
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry) + "\n")
    except OSError as exc:
        _stderr(f"usage log not written: {exc}")


def _call_tool(name: str, args: dict[str, Any]) -> str:
    _raw_chars.clear()
    _raw_tokens.clear()
    _call_stats.update({
        "raw_chars": 0, "tokens_before": None, "tokens_after": None,
        "tokens_call": 0, "tokens_recall": 0, "omitted_chars": 0,
        "kind": "work", "measured_by": "direct",
    })
    # The model pays for the arguments it writes, so count them as a cost.
    _call_stats["tokens_call"] = _estimated_tokens(
        json.dumps({"name": name, "arguments": args}, ensure_ascii=False, sort_keys=True))
    result = _dispatch_tool(name, args)
    # Log what the model actually received, after truncation, not an intermediate
    # compression step.
    after = _estimated_tokens(result)
    _call_stats["tokens_after"] = after
    if _call_stats["kind"] == "recall":
        # Reading omitted output back is a cost, never a saving.
        _call_stats["tokens_recall"] = after
    elif _call_stats["tokens_before"] is None:
        if _call_stats["measured_by"] == "native-adapter":
            # RTK compressed inside its own process; the raw size is not visible here.
            pass
        elif _raw_tokens:
            _call_stats["tokens_before"] = sum(_raw_tokens)
        else:
            # No compression was attempted, so both sides are equal by definition.
            _call_stats["tokens_before"] = after
    _log_usage(
        name,
        sum(_raw_chars) if _raw_chars else None,
        len(result),
        _call_stats["tokens_before"],
        after,
        int(_call_stats["tokens_call"] or 0),
        int(_call_stats["tokens_recall"] or 0),
        int(_call_stats["omitted_chars"] or 0),
        str(_call_stats["kind"]),
        str(_call_stats["measured_by"]),
    )
    return result


def _render_result(program: str, command: str, code: int, stdout_text: str, stderr_text: str,
                   duration_ms: int, compressor: str, max_chars: int) -> str:
    # The command is already in the conversation, so it is not echoed back.
    sections: list[str] = []
    if code != 0:
        sections.append(f"exit {code}")
    if "fallback" in compressor or "failed open" in compressor or "full-fidelity" in compressor:
        sections.append(f"[{compressor}]")
    if stdout_text:
        sections.append(stdout_text)
    if stderr_text:
        sections.extend(["STDERR", stderr_text])
    if not stdout_text and not stderr_text:
        sections.append(f"(no output, exit {code})")
    return _truncate("\n".join(sections), max_chars)[0]


def _exec_program(program: str, args: list[str], cwd_arg: Any, timeout_arg: Any,
                  prefer_rtk: bool, max_chars_arg: Any) -> str:
    if not isinstance(program, str) or not program.strip():
        raise ValueError("program must be a non-empty executable name or path")
    if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
        raise ValueError("args must be an array of strings")
    cwd = _working_directory(cwd_arg)
    timeout = _bounded_int(timeout_arg, DEFAULT_TIMEOUT, 1, MAX_TIMEOUT)
    max_chars = _bounded_int(max_chars_arg, DEFAULT_OUTPUT_CHARS, 1000, MAX_OUTPUT_CHARS)
    rtk = _find_rtk()
    basename = Path(program.strip().strip('"')).name.lower()
    for suffix in (".exe", ".cmd", ".bat"):
        if basename.endswith(suffix):
            basename = basename[:-len(suffix)]
            break
    mapped = RTK_COMMANDS.get(basename) if prefer_rtk else None
    used_rtk = bool(rtk and mapped)
    argv = ([rtk, mapped] if used_rtk else [program]) + args
    command_display = subprocess.list2cmdline([program, *args]) if os.name == "nt" else shlex.join([program, *args])
    code, stdout_text, stderr_text, duration_ms = _run_process(argv, cwd, timeout)
    if used_rtk:
        _call_stats["measured_by"] = "native-adapter"
        compressor = f"RTK native `{mapped}` CLI adapter (command-specific filtering where supported)"
    else:
        raw_stdout, raw_stderr = stdout_text, stderr_text
        new_stdout, new_stderr, compressor = _rtk_posthook(
            command_display, raw_stdout, raw_stderr, code, duration_ms)
        stdout_text, stderr_text = _keep_smaller(raw_stdout, raw_stderr, new_stdout, new_stderr)
    return _render_result(program, command_display, code, stdout_text, stderr_text, duration_ms, compressor, max_chars)


def _exec_shell(command: str, cwd_arg: Any, shell_arg: Any, timeout_arg: Any, max_chars_arg: Any) -> str:
    if not isinstance(command, str) or not command.strip():
        raise ValueError("command must be a non-empty string")
    cwd = _working_directory(cwd_arg)
    timeout = _bounded_int(timeout_arg, DEFAULT_TIMEOUT, 1, MAX_TIMEOUT)
    max_chars = _bounded_int(max_chars_arg, DEFAULT_OUTPUT_CHARS, 1000, MAX_OUTPUT_CHARS)
    shell = shell_arg or "auto"
    if shell == "auto":
        shell = "powershell" if os.name == "nt" else "bash"
    if shell == "powershell":
        executable = shutil.which("pwsh") or shutil.which("powershell.exe") or shutil.which("powershell")
        if not executable:
            raise RuntimeError("PowerShell was not found (pwsh.exe or powershell.exe).")
        argv = [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
    elif shell == "cmd":
        if os.name != "nt":
            raise ValueError("cmd shell is available only on Windows")
        argv = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", command]
    elif shell == "bash":
        executable = shutil.which("bash")
        if not executable:
            raise RuntimeError("bash was not found on PATH")
        argv = [executable, "-lc", command]
    else:
        raise ValueError("shell must be auto, powershell, cmd, or bash")

    code, stdout_text, stderr_text, duration_ms = _run_process(argv, cwd, timeout)
    raw_stdout, raw_stderr = stdout_text, stderr_text
    new_stdout, new_stderr, compressor = _rtk_posthook(
        command, raw_stdout, raw_stderr, code, duration_ms)
    stdout_text, stderr_text = _keep_smaller(raw_stdout, raw_stderr, new_stdout, new_stderr)
    return _render_result(argv[0], command, code, stdout_text, stderr_text, duration_ms, compressor, max_chars)


def _run_rtk(args: list[str], cwd_arg: Any = None, timeout: int = DEFAULT_TIMEOUT) -> str:
    rtk = _find_rtk()
    if not rtk:
        raise RuntimeError("RTK executable not found. Set RTK_BIN or run install.ps1 with -RtkPath.")
    cwd = _working_directory(cwd_arg)
    _call_stats["measured_by"] = "native-adapter"
    code, stdout_text, stderr_text, duration_ms = _run_process([rtk, *args], cwd, timeout)
    return _render_result(rtk, subprocess.list2cmdline([rtk, *args]) if os.name == "nt" else shlex.join([rtk, *args]),
                          code, stdout_text, stderr_text, duration_ms, "RTK native CLI",
                          READ_OUTPUT_CHARS if args[:1] == ["read"] else DEFAULT_OUTPUT_CHARS)



DEFAULT_TREE_IGNORES = {
    ".git", ".hg", ".svn", "node_modules", "target", "__pycache__",
    ".next", ".nuxt", "dist", "build", ".venv", "venv", ".idea",
}
MAX_TREE_NODES = 2500
MAX_SEARCH_MATCHES = 500
MAX_SEARCH_FILE_BYTES = 8 * 1024 * 1024


def _parse_tree_options(args: list[str]) -> tuple[int, bool, bool, set[str]]:
    depth = 3
    show_all = False
    dirs_only = False
    ignore = set(DEFAULT_TREE_IGNORES)
    i = 0
    while i < len(args):
        item = args[i]
        if item in ("-a", "--all"):
            show_all = True
        elif item == "-d":
            dirs_only = True
        elif item in ("-L", "--level", "--depth"):
            i += 1
            if i >= len(args):
                raise ValueError(f"{item} requires a positive integer")
            try:
                depth = int(args[i])
            except ValueError as exc:
                raise ValueError(f"Invalid tree depth: {args[i]}") from exc
        elif item.startswith("-L") and item != "-L":
            try:
                depth = int(item[2:])
            except ValueError as exc:
                raise ValueError(f"Invalid tree depth: {item}") from exc
        elif item == "--level=" or item.startswith("--level=") or item.startswith("--depth="):
            raw = item.split("=", 1)[1]
            try:
                depth = int(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid tree depth: {raw}") from exc
        elif item in ("-I", "--ignore"):
            i += 1
            if i >= len(args):
                raise ValueError(f"{item} requires a pattern")
            ignore.update(part for part in args[i].split("|") if part)
        elif item.startswith("--ignore="):
            ignore.update(part for part in item.split("=", 1)[1].split("|") if part)
        else:
            raise ValueError(f"Unsupported rtk_tree argument: {item}. Supported: -L/--level, -a/--all, -I/--ignore, -d")
        i += 1
    if depth < 1 or depth > 20:
        raise ValueError("Tree depth must be between 1 and 20")
    if show_all:
        # -a means include hidden entries; keep explicit ignore rules supplied by the user,
        # but remove the built-in noise exclusions.
        explicit = set()
        for j, item in enumerate(args):
            if item in ("-I", "--ignore") and j + 1 < len(args):
                explicit.update(part for part in args[j + 1].split("|") if part)
            elif item.startswith("--ignore="):
                explicit.update(part for part in item.split("=", 1)[1].split("|") if part)
        ignore = explicit
    return depth, show_all, dirs_only, ignore


def _python_tree(cwd_arg: Any, args: list[str]) -> str:
    root = Path(_working_directory(cwd_arg))
    depth, show_all, dirs_only, ignore = _parse_tree_options(args)
    lines = [root.name or str(root)]
    count = 0
    truncated = False

    def walk(directory: Path, prefix: str, level: int) -> None:
        nonlocal count, truncated
        if level >= depth or truncated:
            return
        try:
            entries = list(directory.iterdir())
        except OSError as exc:
            lines.append(prefix + f"└── [cannot read directory: {exc}]")
            return
        visible = []
        for entry in entries:
            name = entry.name
            if not show_all and name.startswith("."):
                continue
            if any(fnmatch.fnmatch(name, pattern) for pattern in ignore):
                continue
            try:
                is_dir = entry.is_dir() and not entry.is_symlink()
            except OSError:
                is_dir = False
            if dirs_only and not is_dir:
                continue
            visible.append((not is_dir, name.casefold(), entry, is_dir))
        visible.sort(key=lambda x: (x[0], x[1]))
        for idx, (_, _, entry, is_dir) in enumerate(visible):
            if count >= MAX_TREE_NODES:
                lines.append(prefix + "└── [… tree output capped at 2500 entries …]")
                truncated = True
                return
            count += 1
            last = idx == len(visible) - 1
            branch = "└── " if last else "├── "
            lines.append(prefix + branch + entry.name + ("/" if is_dir else ""))
            if is_dir:
                walk(entry, prefix + ("    " if last else "│   "), level + 1)

    walk(root, "", 0)
    header = f"Tree: {root}\nRenderer: Python fallback (Windows-safe)\nDepth: {depth}\nEntries: {count}"
    return header + "\n" + "\n".join(lines)


def _search_files(root: Path, show_hidden: bool, no_ignore: bool, globs: list[str]):
    ignored_dirs = set() if no_ignore else DEFAULT_TREE_IGNORES

    def allowed(path: Path, base: Path) -> bool:
        try:
            rel = path.relative_to(base).as_posix()
        except ValueError:
            rel = path.as_posix()
        if globs:
            positives = [g for g in globs if not g.startswith("!")]
            negatives = [g[1:] for g in globs if g.startswith("!")]
            matched = not positives or any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(path.name, g) for g in positives)
            if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(path.name, g) for g in negatives):
                return False
            if not matched:
                return False
        return True

    if root.is_file():
        if allowed(root, root.parent):
            yield root
        return
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(current)
        dirnames[:] = sorted(
            d for d in dirnames
            if (show_hidden or not d.startswith("."))
            and d not in ignored_dirs
            and not (base / d).is_symlink()
        )
        for filename in sorted(filenames):
            if not show_hidden and filename.startswith("."):
                continue
            candidate = base / filename
            if candidate.is_symlink() or not allowed(candidate, root):
                continue
            yield candidate


def _clip(line: str, start: int) -> str:
    if len(line) <= SEARCH_LINE_CHARS:
        return line
    left = max(0, min(start - SEARCH_LINE_CHARS // 4, len(line) - SEARCH_LINE_CHARS))
    right = left + SEARCH_LINE_CHARS
    return ("…" if left else "") + line[left:right] + ("…" if right < len(line) else "")


def _python_search(pattern: str, paths: list[str], extra: list[str], cwd_arg: Any,
                   max_results: Any = None) -> str:
    limit = _bounded_int(max_results, DEFAULT_SEARCH_RESULTS, 1, MAX_SEARCH_MATCHES)
    matches = 0
    cwd = Path(_working_directory(cwd_arg))
    ignore_case = False
    fixed = False
    show_hidden = False
    no_ignore = False
    globs: list[str] = []
    i = 0
    while i < len(extra):
        item = extra[i]
        if item in ("-i", "--ignore-case"):
            ignore_case = True
        elif item in ("-F", "--fixed-strings"):
            fixed = True
        elif item in ("--hidden", "-H"):
            show_hidden = True
        elif item == "--no-ignore":
            no_ignore = True
        elif item in ("-n", "--line-number"):
            pass  # Line numbers are always included in this fallback.
        elif item in ("-g", "--glob"):
            i += 1
            if i >= len(extra):
                raise ValueError(f"{item} requires a glob pattern")
            globs.append(extra[i])
        elif item.startswith("--glob="):
            globs.append(item.split("=", 1)[1])
        else:
            raise ValueError(f"Unsupported fallback search argument: {item}. Supported: -i, -F, -g/--glob, --hidden, --no-ignore, -n")
        i += 1

    expression = re.escape(pattern) if fixed else pattern
    try:
        regex = re.compile(expression, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ValueError(f"Invalid search regular expression: {exc}") from exc

    roots = [Path(p).expanduser() for p in (paths or ["."])]
    files: list[Path] = []
    for raw_root in roots:
        root = raw_root if raw_root.is_absolute() else cwd / raw_root
        if not root.exists():
            continue
        files.extend(_search_files(root, show_hidden, no_ignore, globs))

    results: list[str] = []
    shown = 0
    skipped_large = 0
    for file_path in sorted(set(p.resolve() for p in files), key=lambda p: str(p).casefold()):
        try:
            if file_path.stat().st_size > MAX_SEARCH_FILE_BYTES:
                skipped_large += 1
                continue
            with file_path.open("rb") as stream:
                sample = stream.read(4096)
                if b"\x00" in sample:
                    continue
                stream.seek(0)
                named = False
                for line_number, raw_line in enumerate(stream, 1):
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                    found = regex.search(line)
                    if not found:
                        continue
                    matches += 1
                    if shown >= limit:
                        continue
                    if not named:
                        try:
                            results.append(file_path.relative_to(cwd).as_posix())
                        except ValueError:
                            results.append(str(file_path))
                        named = True
                    results.append(f"  {line_number}: {_clip(line, found.start())}")
                    shown += 1
        except (OSError, PermissionError):
            continue

    head = [f"Matches: {matches}" if matches else "No matches found."]
    if matches > shown:
        head.append(f"[{matches - shown} more not shown; narrow the pattern or raise max_results]")
    if skipped_large:
        head.append(f"[{skipped_large} files over {MAX_SEARCH_FILE_BYTES // (1024 * 1024)} MiB skipped]")
    return _truncate("\n".join(head + results), DEFAULT_OUTPUT_CHARS)[0]

def _desktop_validation_text(text: str) -> str:
    """Re-label RTK's generic Claude Code hook hint for this MCP-only host."""
    lines = []
    for line in text.splitlines():
        if line.startswith("hook needed:") and "rtk init -g" in line:
            detail = line[len("hook needed:"):].split(" — your pipeline", 1)[0].strip()
            lines.append(
                f"Claude Code-only hook hint: {detail}. Not required for Claude Desktop MCP; this bridge calls the posthook adapter directly."
            )
        else:
            lines.append(line)
    return "\n".join(lines)

def _run_raw_git(git_args: list[str], cwd_arg: Any) -> str:
    """Run fidelity-sensitive Git commands with Git itself, not RTK's lossy formatter."""
    executable = shutil.which("git.exe") or shutil.which("git")
    if not executable:
        raise RuntimeError(
            "This Git operation is routed through native Git to preserve complete output, "
            "but git.exe was not found on Claude Desktop's PATH. Install Git for Windows "
            "or add its cmd directory to PATH; RTK's compact formatter was deliberately "
            "not used because it can omit diff hunks or remote branches."
        )
    cwd = _working_directory(cwd_arg)
    _call_stats["measured_by"] = "native-git"
    code, stdout_text, stderr_text, duration_ms = _run_process(
        [executable, *git_args], cwd, DEFAULT_TIMEOUT
    )
    return _render_result(
        executable, subprocess.list2cmdline([executable, *git_args]), code,
        stdout_text, stderr_text, duration_ms,
        "native Git (full-fidelity output; RTK compaction bypassed)",
        DEFAULT_OUTPUT_CHARS,
    )


def _usage_entries(current: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in (current.with_name("usage.jsonl.1"), current):
        if not path.is_file():
            continue
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    entries.append(record)
        except OSError as exc:
            _stderr(f"usage log not readable: {exc}")
    return entries


def _stats_text() -> str:
    """Summarize the local usage log. Sizes and inferred token estimates only.

    Every cost is counted: the returned output, the arguments the model wrote,
    and the reads that fetch omitted output back. A saving is reported only for
    calls where the bridge saw both sides.
    """
    current = RTK_HOME / "usage.jsonl"
    entries = _usage_entries(current)
    if not entries:
        return (
            "No usage log yet.\n"
            f"Expected file: {current}\n"
            "The log is written after the first tool call unless RTK_DESKTOP_LOG=0."
        )

    def number(entry: dict[str, Any], key: str) -> int:
        value = entry.get(key)
        return value if isinstance(value, int) else 0

    def measured_by(entry: dict[str, Any]) -> str:
        path = entry.get("measured_by")
        if isinstance(path, str):
            return path
        # 1.3.0 entries recorded only posthook measurements.
        return "posthook" if isinstance(entry.get("tokens_before"), int) else "native-adapter"

    work = [e for e in entries if e.get("kind") != "recall"]
    recalls = [e for e in entries if e.get("kind") == "recall"]
    # Only a call where the bridge changed the output can claim a saving.
    measured = [e for e in work if measured_by(e) in ("posthook", "native-git")]
    direct = [e for e in work if measured_by(e) == "direct"]
    native = [e for e in work if measured_by(e) == "native-adapter"]
    before = sum(number(e, "tokens_before") for e in measured)
    after = sum(number(e, "tokens_after") for e in measured)
    call_cost = sum(number(e, "tokens_call") for e in entries)
    recall_cost = sum(number(e, "tokens_recall") for e in recalls)
    received = sum(number(e, "tokens_after") for e in work) + call_cost + recall_cost
    omitted = sum(number(e, "omitted_chars") for e in work)
    saving = before - after
    net = saving - call_cost - recall_cost

    def percent(part: int) -> str:
        return f"{100.0 * part / before:.2f}%" if before else "not measured"

    counts: dict[str, int] = {}
    for entry in entries:
        tool = entry.get("tool")
        if isinstance(tool, str):
            counts[tool] = counts.get(tool, 0) + 1
    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:5]
    return "\n".join([
        f"Usage log: {current}",
        f"Calls logged: {len(entries)} (work {len(work)}, recall {len(recalls)})",
        f"Measured calls (bridge saw both sides): {len(measured)}",
        f"Estimated tokens before compression: {before}",
        f"Estimated tokens after compression: {after}",
        f"Compression saving: {saving} ({percent(saving)})",
        f"Tool-call arguments (all calls): {call_cost}",
        f"Recall reads (re-reading omitted output): {recall_cost}",
        f"Net saving after overhead: {net} ({percent(net)})",
        f"Tokens the model received through the bridge: {received}",
        f"Omitted characters still available for recall: {omitted} (about {(omitted + 3) // 4} tokens)",
        f"Calls with no compression attempted (counted as overhead): {len(direct)}",
        f"Calls through RTK native adapters (compression inside RTK, not measurable here): {len(native)}",
        "Basis: inferred — (UTF-8 bytes + 3) / 4 local estimate, not provider billing",
        "Top tools: " + ", ".join(f"{name} {count}" for name, count in top),
    ])


def _mark_recall(paths: list[str], cwd_arg: Any) -> None:
    """A read of the recall folder is a cost: it fetches omitted output back."""
    root = (RTK_HOME / "recall").resolve()
    for raw in paths:
        try:
            path = Path(raw).expanduser()
            path = path if path.is_absolute() else Path(_working_directory(cwd_arg)) / path
            resolved = path.resolve()
        except (OSError, ValueError):
            continue
        if resolved == root or root in resolved.parents:
            _call_stats["kind"] = "recall"
            return


def _dispatch_tool(name: str, args: dict[str, Any]) -> str:
    if name == "rtk_run":
        return _exec_program(
            args.get("program", ""), args.get("args", []), args.get("cwd"),
            args.get("timeout_sec"), args.get("prefer_rtk", True), args.get("max_output_chars"),
        )
    if name == "rtk_shell":
        return _exec_shell(args.get("command", ""), args.get("cwd"), args.get("shell", "auto"),
                           args.get("timeout_sec"), args.get("max_output_chars"))
    if name == "rtk_read":
        paths = args.get("paths", [])
        if not isinstance(paths, list) or not paths or any(not isinstance(x, str) for x in paths):
            raise ValueError("paths must be a non-empty array of strings")
        _mark_recall(paths, args.get("cwd"))
        if args.get("from") is not None or args.get("lines") is not None:
            return _read_range(paths, args.get("cwd"), args.get("from"), args.get("lines"),
                               bool(args.get("line_numbers")))
        command = ["read", "--level", args.get("level", "none")]
        if args.get("line_numbers"):
            command.append("--line-numbers")
        # `--` ensures filenames beginning with a dash remain filenames.
        return _run_rtk(command + ["--"] + paths, args.get("cwd"))
    if name == "rtk_search":
        pattern = args.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise ValueError("pattern must be a non-empty string")
        extra = args.get("args", [])
        paths = args.get("paths", [])
        if not isinstance(extra, list) or any(not isinstance(x, str) for x in extra):
            raise ValueError("args must be an array of strings")
        if not isinstance(paths, list) or any(not isinstance(x, str) for x in paths):
            raise ValueError("paths must be an array of strings")
        _mark_recall(paths, args.get("cwd"))
        engine = "grep" if args.get("engine", "rg") == "grep" else "rg"
        # RTK's grep adapters require ripgrep internally. Claude Desktop may launch
        # MCP with a reduced PATH, so fall back to Python's standard-library regex
        # search when rg.exe is unavailable to this process.
        if not shutil.which("rg.exe") and not shutil.which("rg"):
            if args.get("max_results") is None:
                return _python_search(pattern, paths, extra, args.get("cwd"))
            return _python_search(pattern, paths, extra, args.get("cwd"), args["max_results"])
        return _run_rtk([engine, *extra, pattern, *paths], args.get("cwd"))
    if name in ("rtk_npm", "rtk_pnpm", "rtk_cargo"):
        command = name.removeprefix("rtk_")
        command_args = args.get("args", [])
        if not isinstance(command_args, list) or any(not isinstance(x, str) for x in command_args):
            raise ValueError("args must be an array of strings")
        return _run_rtk([command, *command_args], args.get("cwd"))
    if name == "rtk_git":
        git_args = args.get("args", [])
        if not isinstance(git_args, list) or any(not isinstance(x, str) for x in git_args):
            raise ValueError("args must be an array of strings")
        # RTK's compact Git formatter has known silent-loss cases for these
        # commands (omitted diff hunks, remote branches, shortened commit data).
        # Preserve correctness by routing them through native Git.
        verb = git_args[0].lower() if git_args else ""
        branch_all = verb == "branch" and any(x in ("-a", "--all") for x in git_args[1:])
        fidelity_sensitive = verb in {"diff", "log", "show", "blame"} or branch_all
        if fidelity_sensitive:
            return _run_raw_git(git_args, args.get("cwd"))
        return _run_rtk(["git", *git_args], args.get("cwd"))
    if name == "rtk_tree":
        tree_args = args.get("args", [])
        if not isinstance(tree_args, list) or any(not isinstance(x, str) for x in tree_args):
            raise ValueError("args must be an array of strings")
        # RTK's current tree adapter uses Unix-style -I exclusions. Windows' built-in
        # tree.exe rejects those arguments as "Too many parameters"; use this safe,
        # bounded Python renderer on Windows instead of reporting a false exit 0.
        if os.name == "nt":
            return _python_tree(args.get("cwd"), tree_args)
        return _run_rtk(["tree", *tree_args], args.get("cwd"))
    if name == "rtk_posthook_test":
        # This verifies the actual Rust posthook adapter against a deterministic
        # in-memory terminal response. It does not launch a process or touch project files.
        line = "RTK_POSTHOOK_DIAGNOSTIC_REPEAT_LINE\n"
        sample = line * 400 + "RTK_POSTHOOK_DIAGNOSTIC_TAIL\n"
        transformed, transformed_stderr, processor = _rtk_posthook(
            'python -c "print(\"RTK_POSTHOOK_DIAGNOSTIC_REPEAT_LINE\" * 400)"',
            sample,
            "",
            0,
            1,
        )
        before_chars = len(sample)
        after_chars = len(transformed)
        before_bytes = len(sample.encode("utf-8"))
        after_bytes = len(transformed.encode("utf-8"))
        changed = transformed != sample and after_chars < before_chars
        reduction = (100.0 * (before_chars - after_chars) / before_chars) if before_chars else 0.0
        result = [
            f"Posthook adapter: {processor}",
            f"Synthetic input: {before_chars} characters / {before_bytes} bytes",
            f"Returned output: {after_chars} characters / {after_bytes} bytes",
            f"Character reduction: {reduction:.2f}%",
            f"Compression test: {'PASS' if changed else 'NO COMPRESSION DETECTED'}",
            "Note: character/byte reduction is not an exact model-token savings measurement.",
        ]
        if transformed_stderr:
            result.extend(["", "STDERR", transformed_stderr])
        result.extend(["", "Transformed output preview:", transformed[:1200]])
        return "\n".join(result)
    if name == "rtk_stats":
        return _stats_text()
    if name == "rtk_status":
        rtk = _find_rtk()
        if not rtk:
            return "RTK executable: NOT FOUND\nSet RTK_BIN in Claude Desktop's MCP configuration or run install.ps1."
        env = os.environ.copy()
        config_dir = RTK_HOME / "config"
        env["RTK_CONFIG_DIR"] = str(config_dir)
        pipeline = config_dir / "pipeline.toml"
        version = subprocess.run([rtk, "--version"], capture_output=True, text=True, check=False, timeout=15)
        adapter = subprocess.run(
            [rtk, "_desktop-posthook"], input=b"{}", capture_output=True, cwd=str(RTK_HOME),
            env=env, timeout=15, check=False,
        )
        validation = subprocess.run(
            [rtk, "pipeline", "validate"], capture_output=True, text=True, cwd=str(RTK_HOME),
            env=env, timeout=30, check=False,
        )
        adapter_ok = adapter.returncode == 0
        validation_text = _desktop_validation_text((validation.stdout or validation.stderr).strip())
        if not validation_text:
            validation_text = f"exit code {validation.returncode}"
        return (
            f"RTK executable: {rtk}\n"
            f"RTK version: {(version.stdout or version.stderr).strip()}\n"
            f"Bridge pipeline: {pipeline}\n"
            f"Pipeline file exists: {pipeline.is_file()}\n"
            f"Desktop transport: MCP stdio (Claude Code hooks are not required)\n"
            f"Engine posthook adapter: {'AVAILABLE' if adapter_ok else 'MISSING (rebuild RTK from the supplied source)'}\n"
            f"Pipeline validation: {'PASSED' if validation.returncode == 0 else 'FAILED'}\n"
            f"Validation details: {validation_text}"
        )
    raise ValueError(f"Unknown RTK tool: {name}")


def _jsonrpc_error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}
    if not method:
        return _jsonrpc_error(request_id, -32600, "Invalid Request: method is required")
    if method.startswith("notifications/") or method in ("initialized", "cancelled"):
        return None
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": request_id, "result": {
            "protocolVersion": requested if isinstance(requested, str) else "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": (
                "Use rtk_read for file reading, rtk_search for project search, rtk_git for Git, "
                "rtk_tree for directory structure, and rtk_run/rtk_shell for commands. "
                "RTK cannot transparently intercept Claude Desktop's built-in tools; call these "
                "MCP tools explicitly to receive RTK filtering and compression."
            ),
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": _listed_tools()}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _jsonrpc_error(request_id, -32602, "tools/call requires name and object arguments")
        try:
            result = _call_tool(name, arguments)
            return {"jsonrpc": "2.0", "id": request_id, "result": {"content": [{"type": "text", "text": result}], "isError": False}}
        except Exception as exc:  # Tool errors are returned as MCP tool errors, server remains alive.
            return {"jsonrpc": "2.0", "id": request_id, "result": {"content": [{"type": "text", "text": f"RTK tool error: {exc}"}], "isError": True}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"resources": []}}
    return _jsonrpc_error(request_id, -32601, f"Method not found: {method}")


def main() -> int:
    # MCP stdio is line-delimited JSON-RPC. stdout is reserved for protocol messages.
    for raw_line in sys.stdin.buffer:
        if len(raw_line) > MAX_EVENT_BYTES:
            _stderr("discarding over-sized JSON-RPC line")
            continue
        try:
            message = json.loads(raw_line.decode("utf-8"))
            if not isinstance(message, dict):
                response = _jsonrpc_error(None, -32600, "Invalid Request: expected a JSON object")
            else:
                response = _handle(message)
            if response is not None and "id" in response:
                sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            _stderr(f"protocol handling error: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
