# Contributing

- Keep RTK upstream source changes isolated in `patches/` and document the exact source snapshot.
- Never change `vendor/rtk-upstream-source.zip` without updating its SHA-256, upstream notes, and patch tests.
- Keep the MCP bridge standard-library-only unless there is a documented need for a dependency.
- Run `python -m unittest discover -s desktop/tests -v` before submitting changes.
- For Windows packaging changes, run `scripts/build-bundle.ps1` on Windows and test the output on a clean Windows x64 machine without Python or Build Tools installed.
- Do not add API keys, personal paths, user data, or local RTK databases to the repository.
- Update English and Arabic README files together.
