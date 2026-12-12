#!/usr/bin/env python3
"""Estimate raw vs RTK-posthook result tokens with the optional `ctok` package.

This is an offline estimate, not an Anthropic-authoritative token count. It does
not call an API, send data over the network, or generate a model response.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shlex
import subprocess
import sys
from pathlib import Path


def load_bridge(bridge_file: Path, rtk_binary: Path, bridge_home: Path):
    os.environ["RTK_BIN"] = str(rtk_binary.resolve())
    os.environ["RTK_DESKTOP_HOME"] = str(bridge_home.resolve())
    os.environ.setdefault("PYTHONUTF8", "1")

    spec = importlib.util.spec_from_file_location("rtk_desktop_mcp_benchmark", bridge_file)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load Bridge module: {bridge_file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def windows_default_bridge_home() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "RTK" / "ClaudeDesktopBridge"
    return Path.home() / ".local" / "share" / "RTK" / "ClaudeDesktopBridge"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare raw and RTK-posthook output text using an offline tokenizer estimate."
    )
    parser.add_argument("--project", required=True, type=Path, help="Working directory for the read-only command")
    parser.add_argument("--rtk", required=True, type=Path, help="Path to the patched RTK executable")
    parser.add_argument(
        "--bridge-home", type=Path, default=windows_default_bridge_home(),
        help="Installed Bridge home (default: %%LOCALAPPDATA%%/RTK/ClaudeDesktopBridge)",
    )
    parser.add_argument("--bridge-file", type=Path, default=Path(__file__).resolve().parents[1] / "desktop" / "rtk_desktop_mcp.py")
    parser.add_argument("--tokenizer-family", default="4.8", help="ctok tokenizer family (default: 4.8)")
    parser.add_argument("--timeout", type=int, default=180, help="Command timeout in seconds (default: 180)")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command and arguments after --")
    args = parser.parse_args()

    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("provide a command after --, e.g. -- cmd.exe /d /c dir /s /b tests")

    project = args.project.resolve()
    rtk_binary = args.rtk.resolve()
    bridge_home = args.bridge_home.resolve()
    bridge_file = args.bridge_file.resolve()
    for label, path in (("project directory", project), ("RTK executable", rtk_binary), ("Bridge file", bridge_file)):
        if not path.exists():
            raise FileNotFoundError(f"{label} not found: {path}")
    if not project.is_dir():
        raise NotADirectoryError(f"Project path is not a directory: {project}")

    try:
        from ctok import token_count
    except ImportError as exc:
        raise RuntimeError("Missing optional dependency. Install with: python -m pip install ctok") from exc

    bridge = load_bridge(bridge_file, rtk_binary, bridge_home)
    command_display = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)

    print("RTK Desktop Bridge — offline token estimate")
    print("No API request, no network transmission, and no model generation.")
    print("ctok is an unofficial tokenizer reconstruction; counts are estimates.\n")
    print(f"Bridge version: {getattr(bridge, 'SERVER_VERSION', 'unknown')}")
    print(f"Project: {project}")
    print(f"RTK: {rtk_binary}")
    print(f"Bridge home: {bridge_home}")
    print(f"Tokenizer family: ctok {args.tokenizer_family}")
    print(f"Command: {command_display}\n")

    exit_code, raw_stdout, raw_stderr, duration_ms = bridge._run_process(command, str(project), args.timeout)
    compressed_stdout, compressed_stderr, processor = bridge._rtk_posthook(
        command_display, raw_stdout, raw_stderr, exit_code, duration_ms
    )

    raw_text = bridge._render_result(
        command[0], command_display, exit_code, raw_stdout, raw_stderr,
        duration_ms, "RAW BASELINE (posthook bypassed)", bridge.MAX_OUTPUT_CHARS,
    )
    compressed_text = bridge._render_result(
        command[0], command_display, exit_code, compressed_stdout, compressed_stderr,
        duration_ms, processor, bridge.MAX_OUTPUT_CHARS,
    )

    raw_tokens = token_count(raw_text, args.tokenizer_family)
    compressed_tokens = token_count(compressed_text, args.tokenizer_family)
    saved = raw_tokens - compressed_tokens
    reduction = (saved / raw_tokens * 100.0) if raw_tokens else 0.0

    print("========== RESULTS (ESTIMATES) ==========")
    print(f"Command exit code: {exit_code}")
    print(f"Posthook processor: {processor}")
    print(f"Raw:        ~{raw_tokens:,} tokens | {len(raw_text):,} chars | {len(raw_text.encode('utf-8')):,} bytes")
    print(f"RTK:        ~{compressed_tokens:,} tokens | {len(compressed_text):,} chars | {len(compressed_text.encode('utf-8')):,} bytes")
    print(f"Estimated tokens removed: ~{saved:,}")
    print(f"Estimated token reduction: {reduction:.2f}%")
    print("\nScope: textual tool-result body only; excludes conversation history, system prompt, tool schemas,")
    print("MCP framing, user prompt, assistant response, cache effects, and Claude Desktop overhead.")
    print("Do not treat these estimates as exact Anthropic token counts or account usage.")
    return 0 if exit_code == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
