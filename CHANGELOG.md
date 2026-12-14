# Changelog

## 1.3.1 — Full token accounting and two fixes

- Counts every cost in `usage.jsonl`: the returned output, the arguments the model writes for each tool call (`tokens_call`), and the reads that fetch omitted output back (`tokens_recall`).
- `rtk_stats` now reports compression saving, tool-call cost, recall cost, net saving after overhead, and the tokens the model received through the bridge. A saving is claimed only for calls where the bridge saw both sides.
- Records `omitted_chars` for truncated output, so the log shows how much text is still available for recall.
- Fixes `rtk_posthook_test`: it is listed again, so the savings check in the README works.
- Fixes `rtk_stats` undercounting: calls that never went through the posthook are now counted as direct or native-adapter calls instead of being dropped.

## 1.3.0 — Fail-closed size gate and token accounting

- Compression is now fail-closed: the RTK posthook result is used only when it lowers the estimated token count. Equal or larger results return the original output unchanged, so a transform can never cost tokens.
- Adds `rtk_stats`, which reports calls and estimated tokens before/after from `usage.jsonl`.
- `usage.jsonl` now records `tokens_before`, `tokens_after` and `basis: "inferred"` next to the character sizes. No content is logged.
- Token figures use the local `(UTF-8 bytes + 3) / 4` estimate and are labeled inferred; they are not provider billing.
- Fixes the local fallback normalizer: Windows output with `\r\r\n` endings no longer collapses to an empty result.
- The size gate now also rejects a transform that erases all content, even when the empty result is smaller.


## 1.2.2 — Fidelity and installer reliability

- Routes Git `diff`, `log`, `show`, `blame`, and `branch -a/--all` through native Git to avoid known RTK formatter information loss.
- Recall hints are omitted unless the complete hinted output is shorter than the original output.
- Adds opt-in `-EnableDiagnostics` and `-DisableDiagnostics`; the installer preserves the existing setting by default.
- Ignores the stale legacy `rtk-desktop` entry when merging old MCP servers into the active Claude config.
- Prints the active Claude config path and the installed Claude instructions path.
- Fixes the build smoke-test path by defining the staged bridge script before invoking the test.
- Bumps product and MCP bridge version to 1.2.2.

## Unreleased

- `rtk_read` accepts `from`/`lines`.
- Command results no longer echo the command, duration or processing label; `exit N` appears on failure.
- Truncated output is saved under `recall/` (last 50) and can be read back; default command limit is 20,000 characters.
- Python search fallback: 50 matches by default, grouped by file, long lines clipped, remainder counted.
- npm/pnpm/cargo shortcuts and the posthook test are no longer listed by default.
- Local `usage.jsonl` size log.
- `rtk recall --from N --lines M` and an exact-range hint for single cuts.

## 1.2.1 — Windows CI reliability fixes

- Fixes the argument-preservation unit test so it validates the actual subprocess argv list, independent of Windows/POSIX command-display quoting.
- Normalizes the RTK patch file to LF before applying it on Windows, avoiding Git for Windows `core.autocrlf` conversion failures against the LF source snapshot.
- Adds `.gitattributes` rules that preserve patch files as LF in future checkouts.
- Makes the upstream source CI check both validate and actually apply the patch after checking it.
- Keeps the RTK 0.49.0 source snapshot and Bridge server 1.1.0 unchanged.

## 1.2.0 — All-in-One Windows distribution

- Adds full RTK CLI build with the RTK Engine and the tested Desktop posthook patch.
- Adds a private Python embeddable runtime to avoid requiring users to install Python.
- Builds RTK with static MSVC CRT linkage and verifies the binary has no dynamic MSVC CRT imports.
- Bundles the official Python embeddable runtime with its supplied local VCRUNTIME DLLs; no separate VC++ Redistributable installer is used.
- Adds one-click Windows installer and safe uninstaller.
- Adds GitHub Actions for source validation, unit tests, Windows x64 packaging, checksums, and GitHub Releases.
- Keeps the existing MCP bridge server protocol version at 1.1.0.
