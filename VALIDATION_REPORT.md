# Validation report — RTK Desktop Bridge All-in-One 1.3.0

## Changes in this source package

- Product and MCP bridge version: 1.3.0.
- RTK CLI remains pinned to 0.49.0; embedded Python remains pinned to 3.14.11 x64.
- **Fail-closed size gate:** a posthook result is used only when it lowers the estimated token count. Equal or larger results return the original output. Applied to `rtk_run` and `rtk_shell`.
- **Token accounting:** `usage.jsonl` now records `tokens_before`, `tokens_after` and `basis: "inferred"` next to the character sizes. No command, path or content is logged.
- **New `rtk_stats` tool:** reports calls, estimated tokens before/after, reduction and top tools from `usage.jsonl`.
- Token estimate uses `(UTF-8 bytes + 3) / 4`, the same rough rule the Caveman Engine uses for line budgets. It is labeled inferred everywhere.
- Docs updated: `README.md`, `README_AR.md`, `CHANGELOG.md`, `desktop/CLAUDE_DESKTOP_INSTRUCTIONS.md`.

## Checks completed in this environment

- Python syntax compilation for the bridge, smoke test, and benchmark: PASS.
- Bridge unit tests: 34 passed (25 existing + 9 new).
- New tests cover: the token estimate, rejection of equal or larger posthook output, rejection of an empty transform, acceptance of smaller output, rejection through the full `rtk_run` path, `rtk_stats` totals, `rtk_stats` with no log, the new log fields, and `\r\r\n` line endings in the fallback normalizer.
- A local end-to-end run found and fixed two defects: the fallback normalizer blanked every line of Windows output ending in `\r\r\n`, and the size gate accepted that empty result because it was smaller. Both now fail closed to the original output.
- `rtk_git` fidelity routing and existing bridge behavior are unchanged; their tests still pass.

## Checks not completed here

- The actual Windows x64 RTK executable was not rebuilt. This environment has Rust 1.100.1, but no initialized MSVC developer environment with `dumpbin.exe`, and the pinned build script requires Rust 1.91.x. The pinned RTK source archive and patch are retained for the Windows build workflow.
- PowerShell installer execution and a complete Windows All-in-One installation were not run here.
- No real Claude API usage data was available, and no `rtk.exe` was present, so **no real RTK compression ratio is claimed**. Savings must be measured after installation with `rtk_posthook_test` and `rtk_stats`.

## Release note

This ZIP is the **source/build package**, not the end-user Windows installer bundle. Run `scripts\build-bundle.ps1` on a supported Windows maintainer machine, or the GitHub Actions workflow, to produce `RTK-Desktop-Bridge-Setup-Windows-x64.zip`.
