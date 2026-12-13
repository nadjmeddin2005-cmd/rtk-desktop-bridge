# Validation report — RTK Desktop Bridge All-in-One 1.2.2

## Changes in this source package

- Product and MCP bridge version: 1.2.2.
- RTK CLI remains pinned to 0.49.0; embedded Python remains pinned to 3.14.11 x64.
- `rtk_git` routes `diff`, `log`, `show`, `blame`, and `branch -a/--all` through native Git to avoid the audited silent-loss cases in RTK's compact formatter.
- Recall hints are emitted only when the hinted result is shorter than the original in characters; RTK's own token-estimate guard remains in place as a second check.
- Installer supports `-EnableDiagnostics` / `-DisableDiagnostics`, preserves the existing preference on ordinary reinstall, skips the stale legacy `rtk-desktop` entry when merging MCP servers, and prints the active config path.
- Installer command wrapper forwards command-line switches.
- Build script defines the staged bridge path before running the MCP smoke test.

## Checks completed in this environment

- Python syntax compilation for the bridge, smoke test, and benchmark: PASS.
- Bridge unit tests: 25 passed.
- RTK upstream patch `git apply --check`: PASS.
- MCP initialize, tools/list, and rtk_status protocol smoke test using a local RTK stub: PASS. This verifies the bridge protocol and status handling, not the real RTK executable.
- Git fidelity routing exercised against a temporary Git repository: PASS.

## Checks not completed here

- The actual Windows x64 RTK executable was not rebuilt. This environment does not provide the required Windows MSVC/Rust build toolchain and `dumpbin.exe`. The existing pinned RTK source archive and patch are retained for the Windows build workflow.
- PowerShell installer execution and a complete Windows All-in-One installation were not run here.
- No real Claude API usage data was available. No claim of actual Claude token savings is made.

## Release note

This ZIP is the **source/build package**, not the end-user Windows installer bundle. Run `scripts\build-bundle.ps1` on a supported Windows maintainer machine to produce `RTK-Desktop-Bridge-Setup-Windows-x64.zip`.
