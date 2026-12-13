#!/usr/bin/env python3
"""Run an end-to-end MCP stdio smoke test against the staged RTK bridge."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bridge", required=True, type=Path)
    args = parser.parse_args()
    bridge = args.bridge.resolve()
    if not bridge.is_file():
        raise SystemExit(f"Bridge script not found: {bridge}")

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "rtk_status", "arguments": {}}},
    ]
    payload = ("\n".join(json.dumps(item, separators=(",", ":")) for item in requests) + "\n").encode("utf-8")
    completed = subprocess.run(
        [sys.executable, "-S", str(bridge)],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=45,
        check=False,
        env={**os.environ, "RTK_DESKTOP_DIAGNOSTICS": "1"},
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr.decode("utf-8", "replace"))
        raise SystemExit(f"MCP process exited with code {completed.returncode}")

    responses = []
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        if line.strip():
            responses.append(json.loads(line))
    by_id = {item.get("id"): item for item in responses}
    for request_id in (1, 2, 3):
        if request_id not in by_id:
            raise SystemExit(f"Missing MCP response id={request_id}; got {len(responses)} responses")
        if "error" in by_id[request_id]:
            raise SystemExit(f"MCP response id={request_id} returned JSON-RPC error: {by_id[request_id]['error']}")

    server = by_id[1]["result"]["serverInfo"]
    if server.get("name") != "rtk-claude-desktop":
        raise SystemExit(f"Unexpected MCP server identity: {server}")

    tools = by_id[2]["result"]["tools"]
    names = {tool.get("name") for tool in tools}
    if "rtk_status" not in names or "rtk_posthook_test" not in names:
        raise SystemExit("Required RTK tools were not advertised by the MCP server")

    status_result = by_id[3]["result"]
    if status_result.get("isError"):
        raise SystemExit("rtk_status returned an MCP tool error")
    text = "\n".join(item.get("text", "") for item in status_result.get("content", []))
    required = ("RTK version:", "Pipeline file exists: True", "Engine posthook adapter: AVAILABLE", "Pipeline validation: PASSED")
    missing = [item for item in required if item not in text]
    if missing:
        raise SystemExit("rtk_status did not confirm required components: " + ", ".join(missing) + "\n" + text)

    print(f"MCP server: {server['name']} {server.get('version', '')}")
    print(f"MCP tools advertised: {len(tools)}")
    print("RTK status: PASS")
    print(text)
    if completed.stderr:
        print("Bridge stderr:")
        print(completed.stderr.decode("utf-8", "replace"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
