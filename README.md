# RTK Desktop Bridge — All-in-One Windows Release

**One ZIP. One install script. RTK engine + Claude Desktop MCP bridge.**

RTK Desktop Bridge is an independent Windows integration that exposes RTK tools to Claude Desktop through a local MCP server (stdio). The release workflow builds the full RTK CLI with its compression engine and static MSVC CRT linkage, embeds the official Python Windows runtime for the bridge, and creates one end-user ZIP.

> This project is not affiliated with, sponsored by, or endorsed by Anthropic or RTK AI Labs.

> **Pinned baseline:** this release deliberately builds the RTK source snapshot supplied and tested for this integration. Its Cargo package version is `0.49.0`; it is not an automatic build of the newest upstream RTK release. Upgrade the upstream snapshot only after revalidating the patch, Engine configuration, licensing, and clean-machine installer.

## What the user downloads

`RTK-Desktop-Bridge-Setup-Windows-x64.zip` contains:

- `rtk.exe`: the full RTK CLI built with its default `engine` feature and the Desktop posthook adapter patch.
- `bridge/rtk_desktop_mcp.py`: MCP stdio server (Python standard library only).
- `python/`: a private Python embeddable runtime, including its standard library and the unmodified local VCRUNTIME DLLs supplied in the official Python Windows package; a system Python installation is not required.

- Pipeline configuration, install/uninstall scripts, source notices, and the pinned RTK source archive and patch.

The archive is larger than the bridge-only package because it includes the RTK executable, private Python runtime, and upstream source snapshot. It does **not** include Visual Studio or C++ Build Tools.

## End-user installation

1. Install Claude Desktop for Windows.
2. Download and extract `RTK-Desktop-Bridge-Setup-Windows-x64.zip`.
3. Double-click `Install.cmd`, or run `Install.ps1` from PowerShell:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass
   .\Install.ps1
   ```

4. No Visual Studio, C++ Build Tools, system Python, administrator elevation, or separate runtime installation is required by the end-user package. The RTK binary is built with static CRT linkage; the Python runtime carries its own unmodified local VCRUNTIME DLLs.
5. Close and reopen Claude Desktop. The `rtk-desktop` MCP server should then expose the `rtk_*` tools.
6. Ask Claude to call `rtk_status` to verify the RTK binary, Desktop adapter, and pipeline.

Install is per-user under `%LOCALAPPDATA%\RTK\ClaudeDesktopBridge`. The installer backs up the active Claude configuration before changing it and preserves other MCP server entries.

## What it does — and does not do

- It provides MCP tools such as `rtk_run`, `rtk_shell`, `rtk_read`, `rtk_search`, `rtk_tree`, `rtk_git`, `rtk_stats`, `rtk_status`, and `rtk_posthook_test`. npm, pnpm and Cargo go through `rtk_run`; set `RTK_DESKTOP_DIAGNOSTICS=1` to also list those shortcut tools.
- Compression is fail-closed: a posthook result is used only when it lowers the estimated token count; otherwise the original output is returned.
- Output sizes and inferred token estimates (no content) are logged to `usage.jsonl`; set `RTK_DESKTOP_LOG=0` to turn this off. `rtk_stats` summarizes that file, and its numbers are local estimates, not provider billing.
- Truncated output is saved unfiltered under `recall/` (last 50 files) and may contain secrets printed by a command.
- It runs locally over MCP stdio; it does not start a network listener.
- Claude must call the RTK MCP tools. Claude Desktop's built-in tools are not transparently intercepted by this bridge.
- `rtk_tree` and `rtk_search` use safe Python fallbacks on Windows when the native command dependencies are unavailable.
- Output elision may omit content from the immediate response. Preserve recall IDs and use `rtk recall` before making decisions that depend on omitted material.

## Build and release (maintainers)

The repository includes the full upstream RTK source archive used for the tested baseline under `vendor/`. The release workflow:

1. Verifies the source archive SHA-256 and RTK CLI package version.
2. Applies `patches/rtk-desktop-posthook.patch` and fails if it no longer applies.
3. Builds RTK on a GitHub-hosted Windows runner with Rust 1.91.0 and MSVC already provisioned on that runner.
4. Downloads and SHA-256-verifies the official Python 3.14.11 Windows embeddable distribution.
5. Verifies that the Python package contains its local VCRUNTIME DLLs and that `rtk.exe` has no dynamic MSVC CRT imports.
6. Stages all runtime files, validates the RTK adapter and MCP handshake, produces the ZIP, and writes a SHA-256 checksum.

No user installing the release needs Rust, Cargo, Python, Visual Studio, C++ Build Tools, administrator rights, or an additional runtime download.

### Run a local maintainer build

A maintainer who has Rust 1.91.0, Git, and Windows MSVC Build Tools installed can run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\build-bundle.ps1
```

This local developer build downloads and SHA-256-verifies the pinned Python runtime, then outputs the package in `dist/`. The end-user installer needs no further downloads. End users do not run this script.

### Publish on GitHub

See [GITHUB_PUBLISHING.md](GITHUB_PUBLISHING.md). Push the repository and run the CI tests. The All-in-One binary build is intentionally gated until the RTK Engine redistribution terms have been reviewed and the repository variable `RTK_ENGINE_DISTRIBUTION_APPROVED=true` is set by the maintainer.

Standard GitHub-hosted Windows runners are free for public repositories under GitHub's current Actions policy. Private repository usage is subject to plan quotas and billing.

## Verification and benchmark notes

The Bridge's Python unit tests run in GitHub Actions. The Windows release workflow also validates:

- the RTK version and `_desktop-posthook` adapter;
- `rtk pipeline validate` using the bundled pipeline;
- the embedded Python interpreter;
- MCP `initialize` and `tools/list` using the packaged interpreter.

The previously observed 44.26% reduction was an **offline `ctok` estimate for one directory-listing tool result**, not an exact Anthropic count and not a claim about total Claude conversation usage. See `benchmarks/` and the test reports before making performance claims.

## Measuring your own savings

Version 1.3.1 measures locally and labels every token figure `inferred`. It never reports a number it did not see.

1. Install the bundle and restart Claude Desktop.
2. Ask Claude to call `rtk_posthook_test`. It reports characters and bytes before and after for a synthetic 400-line output. `PASS` means the engine posthook changed the sample.
3. Do real work through the bridge, then ask Claude to call `rtk_stats`.
4. For one command compared in detail, run `benchmarks/measure_posthook_tokens.py` with a built `rtk.exe` (it needs the optional `ctok` package).

`rtk_stats` counts all three costs:

- **Returned output:** the tokens the model reads in the tool result.
- **Tool-call arguments:** the tokens the model writes to call the tool.
- **Recall reads:** the tokens spent reading omitted output back from `recall/`.

It reports the compression saving, the overhead, and the net saving after overhead. A saving is claimed only for calls where the bridge changed the output and saw both sides. A call with no compression attempted counts as overhead, not as saving.

What the numbers mean:

- Token counts use `(UTF-8 bytes + 3) / 4`. They are local estimates, not provider billing.
- A call through an RTK native adapter (`rtk_read`, `rtk_search`, `rtk_git`) is logged with `tokens_before: null`, because RTK compresses inside its own process. `rtk_stats` counts those calls separately instead of dropping them.
- The fail-closed gate keeps the original output whenever compression would not be smaller, so a bridge-caused increase cannot appear in the totals.
- A real desktop session also reads the system prompt, tool list and history. Savings on tool output are only one part of the bill.

## License overview

- Original Bridge code: MIT, see `LICENSE`.
- The small RTK CLI patch: Apache-2.0, see `licenses/LICENSE-APACHE-2.0.txt` and `patches/README.md`.
- Bundled RTK source and full `rtk.exe`: retain the upstream licenses and notices, including `engine/LICENSE` (BUSL-1.1 with its Additional Use Grant) and `LICENSE` (Apache-2.0). They are not relicensed by this project.
- Python and Microsoft runtime files retain their respective upstream terms. See `THIRD_PARTY_NOTICES.md` and the `licenses/` folder.

Review the exact upstream RTK Engine license before redistributing or using a release. The Engine license grants copying/modification/redistribution subject to BUSL-1.1 and contains a narrowly worded Additional Use Grant; obtain written clarification from RTK AI Labs if your planned distribution or use goes beyond that grant, particularly for commercial or hosted use.


### Diagnostics and Git fidelity

The installer accepts `-EnableDiagnostics` to expose diagnostic MCP tools. The setting is preserved on reinstall; use `-DisableDiagnostics` to turn it off. Diagnostics are disabled by default to keep the advertised tool list smaller.

For correctness, `rtk_git` runs `diff`, `log`, `show`, `blame`, and `branch -a/--all` with native Git rather than RTK's compact formatter. This avoids known cases where compact summaries omitted diff hunks or remote branches. These commands therefore prioritize complete information over output compression. Git for Windows must be available on PATH for these operations.

The installed Claude instruction file is at `%LOCALAPPDATA%\RTK\ClaudeDesktopBridge\config\CLAUDE_DESKTOP_INSTRUCTIONS.md`. The installer copies it there but does not silently edit Claude's personal instructions; paste its contents into Claude's instructions if you want the tool preference applied.
