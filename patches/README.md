# RTK CLI patch

`rtk-desktop-posthook.patch` adds a narrow hidden `_desktop-posthook` stdin adapter to RTK CLI. It calls the existing RTK PostToolUse pipeline; it does not reimplement the compression engine.

- Upstream: https://github.com/rtk-ai/rtk
- RTK CLI manifest version in the pinned source snapshot: `0.49.0`
- Upstream revision recorded for this source snapshot: `771733e79b5c1b654554a9344cabd14c75f32db1`
- Modified upstream files: `src/lib.rs`, `src/hooks/posthook.rs` and `src/core/retriever.rs`.
- Recall additions: `--from N --lines M` returns exactly that range, and a verified single cut adds that command next to the recall hint.
- The build validates the archive SHA-256, verifies `Cargo.toml` is version 0.49.0, and runs `git apply --check` before applying the patch. It fails closed if the source snapshot or patch changes unexpectedly.

The source archive does not contain its `.git` directory. Reproducibility is therefore pinned by the archive's SHA-256 and patch applicability, not by reading commit metadata from the archive itself. Do not update the RTK archive or patch without re-running the test suite and documenting a new upstream snapshot.

The patch modifies RTK CLI files licensed Apache-2.0. See `LICENSE-APACHE-2.0.txt`. The complete binary also links `rtk-engine`, which remains under BUSL-1.1; see `licenses/RTK-ENGINE-LICENSE.txt` and `THIRD_PARTY_NOTICES.md`.
