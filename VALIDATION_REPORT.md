# Validation report — RTK Desktop Bridge All-in-One 1.2.1

## 1.2.1 CI failure analysis and fixes

- Windows Python matrix failures were caused by a POSIX-specific test assumption: it asserted the single argument `hello world` must appear with single quotes in the rendered command. On Windows, `subprocess.list2cmdline` correctly displays Windows quoting, and the test should check the actual argv array instead. The test now mocks the process boundary and asserts `hello world` remains one argv element.
- The upstream patch check failed because Git for Windows can convert checked-out `.patch` files to CRLF when `core.autocrlf` is enabled, while the pinned source archive contains LF source files. The CI and release build now normalize the patch into a UTF-8/LF temporary file and apply it with `core.autocrlf=false`. `.gitattributes` also preserves `.patch` and `.diff` as LF.
- The source check now runs both `git apply --check` and `git apply` against the exact pinned source archive.

## Checks completed for the 1.2.1 correction in this packaging environment

- Bridge unit tests: **17/17 passed** with the corrected cross-platform argv test.
- Patch applies successfully to the exact pinned RTK source archive after normalizing a CRLF copy of the patch back to LF (reproduces the Windows checkout condition).
- RTK source archive SHA-256 remains unchanged and matches the pinned checksum.
- Windows-hosted GitHub Actions must be rerun to verify the fixes in the actual target environment.

## Checks completed in the packaging environment

- Bridge unit tests: **17/17 passed** (`python -m unittest discover -s desktop/tests -v`).
- Python syntax compilation: **passed** for the Bridge, MCP smoke test, and benchmark utility.
- RTK source archive SHA-256: **passed** against the pinned checksum.
- RTK Cargo manifest version: **0.49.0**.
- RTK Desktop posthook patch applicability: **passed** with `git apply --check` against the exact supplied source archive.
- GitHub Actions YAML parse: **passed**.
- Required packaging files: **present**.
- Basic scan for personal absolute paths and Anthropic API-key prefixes in project text files: **passed**.
- MCP protocol smoke harness: **passed with a fake RTK test double**; this checks MCP initialize, tool listing, server status parsing, and the Bridge process. It is **not** proof that a real Windows RTK binary was built in this environment.

## Checks that must run on GitHub's Windows runner

- Compile the full RTK binary with Rust/MSVC and the `engine` feature.
- Verify the `_desktop-posthook` command exists in the resulting binary.
- Verify static MSVC CRT linkage with `dumpbin /dependents`. The build fails closed if dynamic CRT imports remain.
- Download and SHA-256-verify the official Python 3.14.11 embeddable runtime.
- Run the MCP smoke test against the actual built RTK binary and embedded Python.
- Produce the end-user ZIP and checksum.
- Test `Install.cmd` on a clean Windows x64 machine with Claude Desktop installed, but without Rust, Python, Cargo, Visual Studio, or C++ Build Tools.

## Distribution gate

The All-in-One binary workflow is blocked by default pending review of the RTK Engine BUSL-1.1 Additional Use Grant and the intended redistribution/downstream production use. Do not set `RTK_ENGINE_DISTRIBUTION_APPROVED=true` until the maintainer has confirmed the planned distribution is permitted, obtaining written clarification from RTK AI Labs where necessary.
