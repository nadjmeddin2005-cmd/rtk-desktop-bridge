# Changelog

## 1.2.0 — All-in-One Windows distribution

- Adds full RTK CLI build with the RTK Engine and the tested Desktop posthook patch.
- Adds a private Python embeddable runtime to avoid requiring users to install Python.
- Builds RTK with static MSVC CRT linkage and verifies the binary has no dynamic MSVC CRT imports.
- Bundles the official Python embeddable runtime with its supplied local VCRUNTIME DLLs; no separate VC++ Redistributable installer is used.
- Adds one-click Windows installer and safe uninstaller.
- Adds GitHub Actions for source validation, unit tests, Windows x64 packaging, checksums, and GitHub Releases.
- Keeps the existing MCP bridge server protocol version at 1.1.0.
