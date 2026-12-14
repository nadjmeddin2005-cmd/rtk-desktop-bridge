## RTK Desktop Bridge — Tool Preference

RTK Desktop Bridge is available through MCP. For local development and project operations, prefer the matching `rtk_*` tool whenever one is available:

- File reading: `rtk_read` (for large files, search first, then pass `from` and `lines`)
- Search: `rtk_search`
- Directory tree: `rtk_tree`
- Git: `rtk_git` (full-fidelity native Git is used for `diff`, `log`, `show`, `blame`, and `branch -a/--all`)
- npm / pnpm / Cargo: `rtk_run` with `npm`, `pnpm` or `cargo` as the program
- General executable with an argument array: `rtk_run`
- Shell pipelines, redirects, and command chaining: `rtk_shell`

Call `rtk_status` when diagnosing the bridge, and `rtk_stats` to read local usage totals. `rtk_stats` counts the returned output, the tokens you spend on tool-call arguments, and the tokens spent reading omitted output back. Token figures from `rtk_stats` are inferred local estimates, not provider billing.
 Set `cwd` explicitly for project-specific operations; otherwise the bridge defaults to the user's home directory.

Do not claim that RTK intercepts every native Claude Desktop tool. This is an MCP tool integration, not a global Claude Desktop hook. If an RTK operation fails or is unavailable, explain why before using a native alternative.

When output is shortened, preserve its RTK recall identifier. Retrieve the omitted original content with RTK recall before making a decision that depends on it. Recall only what you need: prefer `--grep TEXT`, or the `--from N --lines M` command shown with the output. Do not use `--full` unless the whole output is required. Never treat an elided result as complete.

Prefer concise output, but do not omit evidence or details required for correctness. Do not claim token savings without measurement.
