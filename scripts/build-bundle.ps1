[CmdletBinding()]
param(
    [string]$OutputDirectory = "",
    [switch]$SkipCargoBuild
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $OutputDirectory = Join-Path $ProjectRoot 'dist'
}
$BuildRoot = Join-Path $ProjectRoot '.build'
$SourceExtract = Join-Path $BuildRoot 'rtk-source'
$PatchedSource = Join-Path $BuildRoot 'rtk-patched'
$BundleRoot = Join-Path $BuildRoot 'RTK-Desktop-Bridge'
$VendorArchive = Join-Path $ProjectRoot 'vendor\rtk-upstream-source.zip'
$VendorHashPath = Join-Path $ProjectRoot 'vendor\rtk-upstream-source.sha256'
$PatchPath = Join-Path $ProjectRoot 'patches\rtk-desktop-posthook.patch'
$PythonVersion = '3.14.11'
$PythonArchiveSha256 = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
$PythonArchiveName = "python-$PythonVersion-embed-amd64.zip"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/$PythonArchiveName"

function Assert-LastExitCode([string]$Description) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed with exit code $LASTEXITCODE"
    }
}
function Copy-RequiredFile([string]$Source, [string]$Destination) {
    if (-not (Test-Path $Source -PathType Leaf)) { throw "Required file missing: $Source" }
    $DestinationParent = Split-Path -Parent $Destination
    New-Item -ItemType Directory -Path $DestinationParent -Force | Out-Null
    Copy-Item $Source $Destination -Force
}

if (-not (Test-Path $VendorArchive -PathType Leaf)) { throw "RTK source archive not found: $VendorArchive" }
if (-not (Test-Path $PatchPath -PathType Leaf)) { throw "RTK patch not found: $PatchPath" }
if (-not (Test-Path $VendorHashPath -PathType Leaf)) { throw "RTK source archive checksum file not found: $VendorHashPath" }

$ExpectedArchiveHash = (Get-Content $VendorHashPath -Raw).Trim().Split(' ')[0].ToLowerInvariant()
$ActualArchiveHash = (Get-FileHash $VendorArchive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ExpectedArchiveHash -ne $ActualArchiveHash) {
    throw "RTK upstream archive SHA-256 mismatch. Expected $ExpectedArchiveHash, got $ActualArchiveHash."
}
Write-Host "Verified RTK source archive SHA-256: $ActualArchiveHash" -ForegroundColor Green

if (Test-Path $BuildRoot) { Remove-Item $BuildRoot -Recurse -Force }
New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

# Normalize the patch to LF. Windows Git may otherwise convert the checked-out
# patch file to CRLF, which makes git apply reject the LF upstream source.
$NormalizedPatchPath = Join-Path $BuildRoot 'rtk-desktop-posthook.lf.patch'
$PatchText = [System.IO.File]::ReadAllText($PatchPath).Replace("`r`n", "`n")
[System.IO.File]::WriteAllText($NormalizedPatchPath, $PatchText, [System.Text.UTF8Encoding]::new($false))

Write-Host 'Extracting pinned RTK upstream source...' -ForegroundColor Cyan
Expand-Archive -LiteralPath $VendorArchive -DestinationPath $SourceExtract -Force
$RtkSource = Join-Path $SourceExtract 'rtk-develop'
if (-not (Test-Path (Join-Path $RtkSource 'Cargo.toml'))) {
    $candidate = Get-ChildItem $SourceExtract -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'Cargo.toml') } | Select-Object -First 1
    if (-not $candidate) { throw 'The RTK source archive did not contain Cargo.toml.' }
    $RtkSource = $candidate.FullName
}
$CargoToml = Get-Content (Join-Path $RtkSource 'Cargo.toml') -Raw
if ($CargoToml -notmatch '(?m)^version\s*=\s*"0\.49\.0"\s*$') {
    throw 'Unexpected RTK version. This All-in-One release is pinned to the tested 0.49.0 source snapshot.'
}
if ($CargoToml -notmatch '(?m)^default\s*=\s*\["engine"\]') {
    throw 'The RTK source does not declare engine as its default feature. Refusing to build an OSS/no-engine binary.'
}
if (-not (Test-Path (Join-Path $RtkSource 'engine\LICENSE'))) { throw 'RTK Engine license file is missing from the source archive.' }

# Patch a disposable source copy. The vendor archive itself remains untouched.
Copy-Item $RtkSource $PatchedSource -Recurse -Force
Push-Location $PatchedSource
try {
    git init --quiet
    & git -c core.autocrlf=false apply --check $NormalizedPatchPath
    Assert-LastExitCode 'RTK Desktop posthook patch check'
    & git -c core.autocrlf=false apply $NormalizedPatchPath
    Assert-LastExitCode 'RTK Desktop posthook patch application'
} finally {
    Pop-Location
}
Write-Host 'Applied and validated the Desktop posthook patch.' -ForegroundColor Green

if (-not $SkipCargoBuild) {
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { throw 'Cargo was not found. Maintainer build requires Rust 1.91.0 and Windows MSVC Build Tools.' }
    $RustVersion = (& rustc --version 2>&1 | Out-String).Trim()
    Write-Host "Rust toolchain: $RustVersion" -ForegroundColor Cyan
    if ($RustVersion -notmatch '1\.91\.') { throw "Rust 1.91.x is required for the pinned RTK source. Found: $RustVersion" }
    Push-Location $PatchedSource
    $PreviousRustFlags = $env:RUSTFLAGS
    try {
        # Link the RTK executable with the MSVC CRT statically so the end-user
        # does not need a system-wide Visual C++ Redistributable.
        $env:RUSTFLAGS = (($PreviousRustFlags + ' -C target-feature=+crt-static').Trim())
        Write-Host 'Building full RTK CLI with default engine feature and static MSVC CRT...' -ForegroundColor Cyan
        & cargo build --locked --release
        Assert-LastExitCode 'cargo build --locked --release'
    } finally {
        $env:RUSTFLAGS = $PreviousRustFlags
        Pop-Location
    }
}

$RtkExe = Join-Path $PatchedSource 'target\release\rtk.exe'
if (-not (Test-Path $RtkExe -PathType Leaf)) { throw "RTK release binary not found: $RtkExe" }
$RtkVersion = (& $RtkExe --version 2>&1 | Out-String).Trim()
Assert-LastExitCode 'RTK version check'
if ($RtkVersion -notmatch '0\.49\.0') { throw "Unexpected RTK binary version: $RtkVersion" }

# Verify the hidden stdin adapter exists in the built binary.
'{}' | & $RtkExe '_desktop-posthook' 2>$null | Out-Null
Assert-LastExitCode 'RTK Desktop posthook adapter check'

# Enforce a self-contained RTK binary: it must not import the dynamic MSVC CRT.
$Dumpbin = Get-Command 'dumpbin.exe' -ErrorAction SilentlyContinue
if (-not $Dumpbin) { throw 'dumpbin.exe was not found. Run the build in an initialized MSVC developer environment.' }
$PeDependencies = (& $Dumpbin.Source '/dependents' $RtkExe 2>&1 | Out-String)
Assert-LastExitCode 'RTK PE dependency inspection'
if ($PeDependencies -match '(?i)\b(VCRUNTIME140(_1)?|MSVCP140(_[0-9]+)?)\.dll\b') {
    throw 'RTK still imports a dynamic MSVC CRT DLL. The All-in-One release must use static CRT linking.'
}
Write-Host 'Verified: RTK executable has no dynamic MSVC CRT dependency.' -ForegroundColor Green

# Stage a predictable end-user folder layout.
New-Item -ItemType Directory -Path $BundleRoot -Force | Out-Null
$RuntimeDir = Join-Path $BundleRoot 'runtime'
$PythonDir = Join-Path $RuntimeDir 'python'
$BridgeDir = Join-Path $BundleRoot 'bridge'
$ConfigDir = Join-Path $BundleRoot 'config'
$LicenseDir = Join-Path $BundleRoot 'licenses'
$SourceDir = Join-Path $BundleRoot 'source'
foreach ($directory in @($RuntimeDir, $PythonDir, $BridgeDir, $ConfigDir, $LicenseDir, $SourceDir)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}
Copy-RequiredFile $RtkExe (Join-Path $RuntimeDir 'rtk.exe')
Copy-RequiredFile (Join-Path $ProjectRoot 'desktop\rtk_desktop_mcp.py') (Join-Path $BridgeDir 'rtk_desktop_mcp.py')
Copy-RequiredFile (Join-Path $ProjectRoot 'desktop\config\pipeline.toml') (Join-Path $ConfigDir 'pipeline.toml')
Copy-RequiredFile (Join-Path $ProjectRoot 'desktop\CLAUDE_DESKTOP_INSTRUCTIONS.md') (Join-Path $ConfigDir 'CLAUDE_DESKTOP_INSTRUCTIONS.md')
Copy-RequiredFile (Join-Path $ProjectRoot 'vendor\rtk-upstream-source.zip') (Join-Path $SourceDir 'rtk-upstream-source.zip')
Copy-RequiredFile (Join-Path $ProjectRoot 'vendor\rtk-upstream-source.sha256') (Join-Path $SourceDir 'rtk-upstream-source.sha256')
Copy-RequiredFile (Join-Path $ProjectRoot 'vendor\UPSTREAM_SNAPSHOT.md') (Join-Path $SourceDir 'UPSTREAM_SNAPSHOT.md')
Copy-RequiredFile $NormalizedPatchPath (Join-Path $SourceDir 'rtk-desktop-posthook.patch')
Copy-RequiredFile (Join-Path $ProjectRoot 'LICENSE') (Join-Path $LicenseDir 'BRIDGE-LICENSE.txt')
Copy-RequiredFile (Join-Path $ProjectRoot 'THIRD_PARTY_NOTICES.md') (Join-Path $LicenseDir 'THIRD_PARTY_NOTICES.md')
Copy-RequiredFile (Join-Path $ProjectRoot 'licenses\RTK-CLI-LICENSE.txt') (Join-Path $LicenseDir 'RTK-CLI-LICENSE.txt')
Copy-RequiredFile (Join-Path $ProjectRoot 'licenses\RTK-ENGINE-LICENSE.txt') (Join-Path $LicenseDir 'RTK-ENGINE-LICENSE.txt')
Copy-RequiredFile (Join-Path $ProjectRoot 'licenses\RTK-PROXY-LICENSE.txt') (Join-Path $LicenseDir 'RTK-PROXY-LICENSE.txt')
Copy-RequiredFile (Join-Path $ProjectRoot 'licenses\LICENSE-APACHE-2.0.txt') (Join-Path $LicenseDir 'RTK-PATCH-APACHE-2.0.txt')
Copy-RequiredFile (Join-Path $ProjectRoot 'licenses\PYTHON-WINDOWS-CRT-NOTICE.txt') (Join-Path $LicenseDir 'PYTHON-WINDOWS-CRT-NOTICE.txt')

# Download and extract the official, isolated Python embeddable distribution.
$Downloads = Join-Path $BuildRoot 'downloads'
New-Item -ItemType Directory -Path $Downloads -Force | Out-Null
$PythonArchive = Join-Path $Downloads $PythonArchiveName
Write-Host "Downloading Python $PythonVersion embeddable package..." -ForegroundColor Cyan
Invoke-WebRequest -Uri $PythonUrl -OutFile $PythonArchive -UseBasicParsing
$DownloadedPythonHash = (Get-FileHash $PythonArchive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($DownloadedPythonHash -ne $PythonArchiveSha256) { throw "Python embeddable package SHA-256 mismatch. Expected $PythonArchiveSha256, got $DownloadedPythonHash." }
Expand-Archive -LiteralPath $PythonArchive -DestinationPath $PythonDir -Force
$PythonExe = Join-Path $PythonDir 'python.exe'
if (-not (Test-Path $PythonExe -PathType Leaf)) { throw 'Python embeddable package did not contain python.exe.' }
$PythonZip = Join-Path $PythonDir 'python314.zip'
if (-not (Test-Path $PythonZip -PathType Leaf)) { throw 'Python embeddable standard library archive python314.zip is missing.' }
foreach ($dll in @('vcruntime140.dll', 'vcruntime140_1.dll')) {
    if (-not (Test-Path (Join-Path $PythonDir $dll) -PathType Leaf)) { throw "Official Python embed package is missing required local runtime DLL: $dll" }
}
$PythonVersionText = (& $PythonExe -S -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>&1 | Out-String).Trim()
Assert-LastExitCode 'Embedded Python startup test'
if ($PythonVersionText -ne $PythonVersion) { throw "Embedded Python version mismatch: expected $PythonVersion, got $PythonVersionText" }
$PythonLicense = Get-ChildItem $PythonDir -File | Where-Object { $_.Name -match '^LICENSE(\.txt)?$' } | Select-Object -First 1
if ($PythonLicense) { Copy-Item $PythonLicense.FullName (Join-Path $LicenseDir 'PYTHON-LICENSE.txt') -Force }
else { throw 'Python license file was not found in the official embeddable package.' }

# The Python embeddable package contains its own VCRUNTIME DLLs. The RTK binary
# has been checked above to use the static MSVC CRT; no separate redistributable is needed.

# Add product metadata and quick-start files.
Copy-RequiredFile (Join-Path $ProjectRoot 'README.md') (Join-Path $BundleRoot 'README.md')
Copy-RequiredFile (Join-Path $ProjectRoot 'README_AR.md') (Join-Path $BundleRoot 'README_AR.md')
Copy-RequiredFile (Join-Path $ProjectRoot 'NOTICE') (Join-Path $LicenseDir 'NOTICE')
Copy-RequiredFile (Join-Path $ProjectRoot 'Install.ps1') (Join-Path $BundleRoot 'Install.ps1')
Copy-RequiredFile (Join-Path $ProjectRoot 'Install.cmd') (Join-Path $BundleRoot 'Install.cmd')
Copy-RequiredFile (Join-Path $ProjectRoot 'Uninstall.ps1') (Join-Path $BundleRoot 'Uninstall.ps1')
@'
Product: RTK Desktop Bridge All-in-One
Bundle version: 1.2.1
Bridge server version: 1.1.0
RTK CLI version: 0.49.0
Python runtime: 3.14.11 x64 embeddable
Architecture: Windows x64
VC++ Runtime: RTK statically linked; Python VCRUNTIME DLLs are included in the official embed package
'@ | Set-Content -Path (Join-Path $BundleRoot 'VERSION.txt') -Encoding UTF8

# Validate pipeline and MCP protocol with the exact embedded runtime and staged RTK binary.
$env:RTK_BIN = Join-Path $RuntimeDir 'rtk.exe'
$env:RTK_DESKTOP_HOME = $BundleRoot
$env:RTK_CONFIG_DIR = $ConfigDir
$PipelineOutput = (& $env:RTK_BIN 'pipeline' 'validate' 2>&1 | Out-String).Trim()
Assert-LastExitCode 'Bundled RTK pipeline validation'
if ($PipelineOutput -notmatch 'pipeline: ok') { throw "Pipeline validation did not report success: $PipelineOutput" }

$SmokeTest = Join-Path $ProjectRoot 'scripts\mcp-smoke-test.py'
$BridgeScript = Join-Path $BridgeDir 'rtk_desktop_mcp.py'
if (-not (Test-Path $BridgeScript -PathType Leaf)) { throw "Staged MCP bridge script not found: $BridgeScript" }
& $PythonExe -S $SmokeTest --bridge $BridgeScript
Assert-LastExitCode 'Embedded Python MCP handshake'

# Package all staged content and create a checksum.
$ZipPath = Join-Path $OutputDirectory 'RTK-Desktop-Bridge-Setup-Windows-x64.zip'
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path (Join-Path $BundleRoot '*') -DestinationPath $ZipPath -CompressionLevel Optimal
$ZipHash = (Get-FileHash $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
$ChecksumPath = "$ZipPath.sha256.txt"
Set-Content -Path $ChecksumPath -Value "$ZipHash  $(Split-Path -Leaf $ZipPath)" -Encoding ASCII

Write-Host ''
Write-Host 'ALL-IN-ONE BUNDLE BUILD SUCCEEDED' -ForegroundColor Green
Write-Host "RTK: $RtkVersion"
Write-Host "Python: $PythonVersionText"
Write-Host "MSVC CRT: statically linked for RTK; Python local runtime DLLs verified"
Write-Host "ZIP: $ZipPath"
Write-Host "ZIP size: $([math]::Round((Get-Item $ZipPath).Length / 1MB, 2)) MB"
Write-Host "SHA-256: $ZipHash"
