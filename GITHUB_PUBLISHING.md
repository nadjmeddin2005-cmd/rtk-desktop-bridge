# GitHub publishing — RTK Desktop Bridge All-in-One 1.2.0

## 1. Create the repository

Create a new GitHub repository named `rtk-desktop-bridge`. Do not initialize it with an extra README or license; this folder already contains them. A public repository is the simplest way to use standard GitHub-hosted Windows runners without consuming private-repository minute quotas.

## 2. Push this source repository

From PowerShell opened in the extracted project root:

```powershell
git init
git add .
git status
git commit -m "Prepare RTK Desktop Bridge All-in-One 1.2.0"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/rtk-desktop-bridge.git
git push -u origin main
```

Replace `YOUR-USERNAME` with your GitHub account name. Review `git status` before committing; the upstream RTK source snapshot is intentionally stored under `vendor/` and is part of this project baseline. The pinned Cargo version is 0.49.0 because it is the source tested with this Bridge; this is not an automatic update to the newest upstream release.

## 3. Let source CI run

Open **Actions** and run **Bridge tests**, or push a commit. This workflow tests the Bridge on Windows and Ubuntu, and verifies the pinned upstream source SHA-256 and patch applicability. It does not distribute the prebuilt RTK Engine binary.

## 4. Important RTK Engine distribution gate

The full RTK CLI binary links `rtk-engine`, whose source snapshot carries BUSL-1.1 with a narrowly worded Additional Use Grant. The source license permits copying/modification/redistribution under its terms, but the grant for production use is specifically worded. Do not assume that every independent redistribution or downstream production use is covered.

Before building or publishing the public All-in-One binary, review the exact `licenses/RTK-ENGINE-LICENSE.txt` and obtain written clarification from RTK AI Labs if your planned free distribution or downstream use is not clearly within the grant. This is a licensing check, not a technical build prerequisite.

The **Build Windows All-in-One** workflow is intentionally blocked by default. Only after you have confirmed that your intended distribution is permitted should you add this repository Actions variable:

- Name: `RTK_ENGINE_DISTRIBUTION_APPROVED`
- Value: `true`

Location: **Settings → Secrets and variables → Actions → Variables → New repository variable**.

Do not set this variable merely to bypass the check. If the terms are unclear, leave it unset and request written guidance from RTK AI Labs.

## 5. Build the end-user ZIP

After the distribution gate is cleared, open **Actions → Build Windows All-in-One → Run workflow**. GitHub's Windows runner:

1. checks the exact RTK source archive SHA-256 and Cargo version;
2. applies the Desktop posthook patch;
3. builds the full RTK CLI with the `engine` feature and static MSVC CRT linkage;
4. downloads the official Python 3.14.11 embeddable ZIP and validates its SHA-256;
5. verifies the Python local VCRUNTIME DLLs and uses `dumpbin` to reject a dynamic MSVC CRT dependency in `rtk.exe`;
6. runs the MCP smoke test and creates the end-user ZIP plus SHA-256 file.

The workflow artifact is named `RTK-Desktop-Bridge-Windows-x64`. Download it from the successful Actions run. Test it on a clean Windows x64 PC with Claude Desktop installed but without Python, Rust, Cargo, Visual Studio, C++ Build Tools, or administrator elevation.

The user-facing package is:

- `RTK-Desktop-Bridge-Setup-Windows-x64.zip`
- `RTK-Desktop-Bridge-Setup-Windows-x64.zip.sha256.txt`

The end user extracts the ZIP and double-clicks `Install.cmd`. The installer copies RTK, the Bridge, Python, and Pipeline into `%LOCALAPPDATA%`, backs up and merges Claude's MCP configuration, and launches Claude Desktop. No system-wide development toolchain is installed.

## 6. Publish a GitHub Release

Only after the clean-machine test succeeds, and only while the distribution approval variable remains correctly set, create and push the version tag:

```powershell
git tag -a v1.2.0 -m "RTK Desktop Bridge All-in-One 1.2.0"
git push origin v1.2.0
```

The workflow builds the same package and attaches the ZIP and SHA-256 file to the GitHub Release.

## 7. Release checklist

- [ ] GitHub Actions Bridge tests pass on Windows and Ubuntu.
- [ ] Upstream RTK source SHA-256 and patch applicability checks pass.
- [ ] RTK builds with the default Engine feature enabled.
- [ ] `_desktop-posthook` exists in the built RTK binary.
- [ ] `dumpbin` confirms the RTK binary has no dynamic MSVC CRT imports.
- [ ] Python 3.14.11 embeddable archive SHA-256 matches the official pinned value.
- [ ] Python local VCRUNTIME DLLs are present in the embeddable package.
- [ ] Bundled Python starts without a system Python installation.
- [ ] MCP initialize/tools-list/rtk_status smoke test passes.
- [ ] Installer tested on clean Windows x64 with Claude Desktop but without Rust, Python, or Build Tools.
- [ ] Other existing Claude MCP server entries are preserved.
- [ ] RTK Engine BUSL-1.1 redistribution and downstream production-use terms have been reviewed.
- [ ] ZIP and checksum are attached to the GitHub Release.
