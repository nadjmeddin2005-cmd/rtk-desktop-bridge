# Third-party notices

This distribution bundles or builds with the components below. Their original copyrights and licenses remain with their respective owners.

## RTK CLI and RTK Engine

- Upstream: https://github.com/rtk-ai/rtk
- Source snapshot supplied to this project: `vendor/rtk-upstream-source.zip`
- RTK package version in its Cargo manifest: `0.49.0`
- Upstream revision recorded in the Desktop patch metadata: `771733e79b5c1b654554a9344cabd14c75f32db1`
- Source archive SHA-256: see `vendor/rtk-upstream-source.sha256`.
- The RTK CLI source is Apache-2.0; see `licenses/RTK-CLI-LICENSE.txt`.
- `rtk-engine` is BUSL-1.1 with its Additional Use Grant and Change Date; see `licenses/RTK-ENGINE-LICENSE.txt`.
- RTK proxy license is included for completeness in `licenses/RTK-PROXY-LICENSE.txt`.
- The patch to RTK CLI is under Apache-2.0; see `licenses/LICENSE-APACHE-2.0.txt` and `patches/README.md`.

This repository does not relicense RTK. The full upstream source archive and license files are carried through to the generated release bundle. Review the exact Engine license before redistributing or using the full binary in production. For permission questions about distribution/use outside the Additional Use Grant, contact RTK AI Labs.

## Python

The release workflow bundles the official Windows embeddable Python 3.14.11 distribution from https://www.python.org/. The Python license is copied into the release bundle from the official package. Python's embeddable distribution is intended for embedding in another application; it does not include pip or third-party packages. The Bridge uses only the Python standard library.

## Microsoft Visual C/C++ runtime code within Python for Windows

The official Python 3.14.11 embeddable Windows package contains `vcruntime140.dll` and `vcruntime140_1.dll`. They are retained unmodified inside the bundled private Python runtime, as supplied by Python.org. The exact CPython v3.14.11 Windows CRT notice is included in `licenses/PYTHON-WINDOWS-CRT-NOTICE.txt`. See the Microsoft Visual C++ redistribution terms. The RTK executable is built with static MSVC CRT linkage and the build fails if `dumpbin` detects a dynamic MSVC CRT dependency.

- https://github.com/python/cpython/blob/v3.14.11/PC/crtlicense.txt
- https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
- https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist

## Anthropic

Claude and Claude Desktop are products and marks of Anthropic. This independent MCP integration is not affiliated with, sponsored by, or endorsed by Anthropic.

## Optional token estimator

The optional offline benchmark may use `ctok` if the maintainer installs it separately. `ctok` is not bundled or required by the Bridge runtime. Its own license and provenance remain with its maintainers.
