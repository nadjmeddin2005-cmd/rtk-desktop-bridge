# RTK upstream source snapshot

The ZIP archive `rtk-upstream-source.zip` is the original RTK source archive supplied by the project owner in this conversation and used to build/test the RTK 0.49.0 binary with the Desktop posthook patch.

- Upstream project: https://github.com/rtk-ai/rtk
- CLI manifest version in the archive: `0.49.0`
- Upstream revision stored as the ZIP archive comment and recorded by the patch metadata: `771733e79b5c1b654554a9344cabd14c75f32db1`
- Archive SHA-256: `b0c06bae5797e1692d34f18eac82c692927c2ff1b336679c8525c3a30221a18d`
- The archive contains no `.git` directory; its ZIP comment records the full upstream revision hash. The exact source bytes are pinned using the archive SHA-256; CI independently checks the version, Engine license, and patch applicability.

Do not replace the archive or modify the expected hash without preparing and testing a new upstream snapshot.
