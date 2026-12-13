[CmdletBinding()]
param(
    [switch]$NoLaunch,
    [switch]$EnableDiagnostics,
    [switch]$DisableDiagnostics
)
$ErrorActionPreference = 'Stop'
if ($EnableDiagnostics -and $DisableDiagnostics) { throw 'Use either -EnableDiagnostics or -DisableDiagnostics, not both.' }

function ConvertTo-Hashtable($InputObject) {
    if ($null -eq $InputObject) { return $null }
    if ($InputObject -is [System.Collections.IDictionary]) {
        $result = @{}
        foreach ($key in $InputObject.Keys) { $result[$key] = ConvertTo-Hashtable $InputObject[$key] }
        return $result
    }
    if ($InputObject -is [System.Management.Automation.PSCustomObject]) {
        $result = @{}
        foreach ($property in $InputObject.PSObject.Properties) { $result[$property.Name] = ConvertTo-Hashtable $property.Value }
        return $result
    }
    if ($InputObject -is [System.Array]) {
        $result = @()
        foreach ($item in $InputObject) { $result += ,(ConvertTo-Hashtable $item) }
        return ,$result
    }
    return $InputObject
}

$PackageRoot = $PSScriptRoot
$InstallDir = Join-Path $env:LOCALAPPDATA 'RTK\ClaudeDesktopBridge'
$RtkSource = Join-Path $PackageRoot 'runtime\rtk.exe'
$PythonSourceDir = Join-Path $PackageRoot 'runtime\python'
$PythonSource = Join-Path $PythonSourceDir 'python.exe'
$BridgeSource = Join-Path $PackageRoot 'bridge\rtk_desktop_mcp.py'
$PipelineSource = Join-Path $PackageRoot 'config\pipeline.toml'

if (-not [Environment]::Is64BitOperatingSystem) {
    throw 'This release supports Windows x64 only.'
}
foreach ($path in @($RtkSource, $PythonSource, $BridgeSource, $PipelineSource, (Join-Path $PythonSourceDir 'python314.zip'), (Join-Path $PythonSourceDir 'vcruntime140.dll'), (Join-Path $PythonSourceDir 'vcruntime140_1.dll'))) {
    if (-not (Test-Path $path -PathType Leaf)) { throw "The All-in-One package is incomplete. Missing: $path" }
}

# Detect a supported Claude Desktop installation and require the app to be closed
# before editing its MCP configuration or replacing runtime files.
$ClaudePackage = $null
try { $ClaudePackage = Get-AppxPackage -Name Claude -ErrorAction SilentlyContinue | Select-Object -First 1 } catch { }
$ClaudeExeCandidates = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Claude\Claude.exe'),
    (Join-Path $env:ProgramFiles 'Claude\Claude.exe')
)
$ClaudeExeFound = @($ClaudeExeCandidates | Where-Object { Test-Path $_ -PathType Leaf }).Count -gt 0
if (-not $ClaudePackage -and -not $ClaudeExeFound) {
    throw 'Claude Desktop was not detected. Install Claude Desktop for Windows first, then run this installer again.'
}
$ClaudeProcesses = @(Get-Process -Name 'Claude' -ErrorAction SilentlyContinue)
if ($ClaudeProcesses.Count -gt 0) {
    throw 'Please exit Claude Desktop completely (including its tray process), then run Install.cmd again.'
}

Write-Host 'RTK Desktop Bridge All-in-One installer' -ForegroundColor Cyan
Write-Host 'Bundled Python runtime DLLs found. RTK is built with static MSVC runtime.' -ForegroundColor Green

$RtkVersionText = (& $RtkSource --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $RtkVersionText -notmatch '0\.49\.0') {
    throw "Bundled RTK executable failed its version check: $RtkVersionText"
}
$PythonVersionText = (& $PythonSource -S -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $PythonVersionText -ne '3.14.11') {
    throw "Bundled Python failed its version check: $PythonVersionText"
}

# Preserve a backup of the old install before replacing runtime files.
if (Test-Path $InstallDir) {
    $Backup = "$InstallDir.backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    New-Item -ItemType Directory -Path $Backup -Force | Out-Null
    foreach ($relative in @('runtime\rtk.exe', 'bridge\rtk_desktop_mcp.py', 'config\pipeline.toml')) {
        $oldPath = Join-Path $InstallDir $relative
        if (Test-Path $oldPath -PathType Leaf) {
            $backupPath = Join-Path $Backup $relative
            New-Item -ItemType Directory -Path (Split-Path -Parent $backupPath) -Force | Out-Null
            Copy-Item $oldPath $backupPath -Force
        }
    }
    Write-Host "Previous files backed up to: $Backup" -ForegroundColor DarkGray
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
foreach ($relative in @('runtime', 'bridge', 'config', 'licenses', 'source')) {
    New-Item -ItemType Directory -Path (Join-Path $InstallDir $relative) -Force | Out-Null
}
Copy-Item (Join-Path $PackageRoot 'runtime\rtk.exe') (Join-Path $InstallDir 'runtime\rtk.exe') -Force
Copy-Item $PythonSourceDir (Join-Path $InstallDir 'runtime\python') -Recurse -Force
Copy-Item $BridgeSource (Join-Path $InstallDir 'bridge\rtk_desktop_mcp.py') -Force
Copy-Item $PipelineSource (Join-Path $InstallDir 'config\pipeline.toml') -Force
Copy-Item (Join-Path $PackageRoot 'config\CLAUDE_DESKTOP_INSTRUCTIONS.md') (Join-Path $InstallDir 'config\CLAUDE_DESKTOP_INSTRUCTIONS.md') -Force
Copy-Item (Join-Path $PackageRoot 'licenses\*') (Join-Path $InstallDir 'licenses') -Recurse -Force
Copy-Item (Join-Path $PackageRoot 'source\*') (Join-Path $InstallDir 'source') -Recurse -Force
Copy-Item (Join-Path $PackageRoot 'VERSION.txt') (Join-Path $InstallDir 'VERSION.txt') -Force

$RtkPath = Join-Path $InstallDir 'runtime\rtk.exe'
$PythonPath = Join-Path $InstallDir 'runtime\python\python.exe'
$BridgePath = Join-Path $InstallDir 'bridge\rtk_desktop_mcp.py'
$env:RTK_BIN = $RtkPath
$env:RTK_DESKTOP_HOME = $InstallDir
$env:RTK_CONFIG_DIR = Join-Path $InstallDir 'config'
'{}' | & $RtkPath '_desktop-posthook' 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'The installed RTK binary is missing the Desktop posthook adapter.' }
$PipelineResult = (& $RtkPath 'pipeline' 'validate' 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $PipelineResult -notmatch 'pipeline: ok') {
    throw "The installed RTK pipeline failed validation: $PipelineResult"
}

# Locate the active Claude Desktop configuration. Packaged MSIX installations
# store settings in Claude-Data/<PackageFamilyName> on the tested app generation.
$LegacyConfigPath = Join-Path $env:APPDATA 'Claude\claude_desktop_config.json'
$ConfigPath = $LegacyConfigPath
if ($ClaudePackage) {
    $MsixConfigDir = Join-Path $env:LOCALAPPDATA "Claude-Data\$($ClaudePackage.PackageFamilyName)"
    $ConfigPath = Join-Path $MsixConfigDir 'claude_desktop_config.json'
}
$ConfigDir = Split-Path -Parent $ConfigPath
New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null

$Config = @{}
if (Test-Path $ConfigPath) {
    $ConfigBackup = "$ConfigPath.bak-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    Copy-Item $ConfigPath $ConfigBackup -Force
    try { $Config = ConvertTo-Hashtable (Get-Content $ConfigPath -Raw | ConvertFrom-Json) }
    catch { throw "Claude configuration is invalid JSON. Backup saved to $ConfigBackup; no config change was made." }
} elseif ($ConfigPath -ne $LegacyConfigPath -and (Test-Path $LegacyConfigPath)) {
    try { $Config = ConvertTo-Hashtable (Get-Content $LegacyConfigPath -Raw | ConvertFrom-Json) }
    catch { throw 'Legacy Claude configuration is invalid JSON; no config change was made.' }
} else {
    $Config = @{}
}

# Merge MCP servers from the legacy location without overwriting entries already
# present in the active MSIX configuration.
if ($ConfigPath -ne $LegacyConfigPath -and (Test-Path $LegacyConfigPath)) {
    try { $LegacyConfig = ConvertTo-Hashtable (Get-Content $LegacyConfigPath -Raw | ConvertFrom-Json) }
    catch { throw 'Legacy Claude configuration is invalid JSON; no config change was made.' }
    if ($LegacyConfig.mcpServers) {
        if (-not $Config.ContainsKey('mcpServers') -or $null -eq $Config.mcpServers) { $Config.mcpServers = @{} }
        foreach ($name in $LegacyConfig.mcpServers.Keys) {
            if ($name -eq 'rtk-desktop') { continue }
            if (-not $Config.mcpServers.ContainsKey($name)) { $Config.mcpServers[$name] = $LegacyConfig.mcpServers[$name] }
        }
    }
}
if (-not $Config.ContainsKey('mcpServers') -or $null -eq $Config.mcpServers) { $Config.mcpServers = @{} }
$DiagnosticsEnabled = $false
if ($Config.mcpServers.ContainsKey('rtk-desktop')) {
    $oldEnv = $Config.mcpServers['rtk-desktop'].env
    if ($oldEnv -and $oldEnv.RTK_DESKTOP_DIAGNOSTICS -eq '1') { $DiagnosticsEnabled = $true }
}
if ($EnableDiagnostics) { $DiagnosticsEnabled = $true }
if ($DisableDiagnostics) { $DiagnosticsEnabled = $false }
$BridgeEnv = @{
    RTK_BIN = $RtkPath
    RTK_DESKTOP_HOME = $InstallDir
    PYTHONUTF8 = '1'
    RTK_CONFIG_DIR = (Join-Path $InstallDir 'config')
}
if ($DiagnosticsEnabled) { $BridgeEnv.RTK_DESKTOP_DIAGNOSTICS = '1' }
$Config.mcpServers['rtk-desktop'] = @{
    command = $PythonPath
    args = @('-S', $BridgePath)
    env = $BridgeEnv
}
$Json = $Config | ConvertTo-Json -Depth 100
[System.IO.File]::WriteAllText($ConfigPath, $Json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))

Write-Host ''
Write-Host 'RTK Desktop Bridge All-in-One installed successfully.' -ForegroundColor Green
Write-Host "RTK: $RtkVersionText"
Write-Host "Python: $PythonVersionText (bundled)"
Write-Host "Install directory: $InstallDir"
Write-Host "Active Claude config: $ConfigPath"
Write-Host "Diagnostics: $(if ($DiagnosticsEnabled) { 'enabled' } else { 'disabled' })"
Write-Host "Claude instructions: $(Join-Path $InstallDir 'config\CLAUDE_DESKTOP_INSTRUCTIONS.md')"
Write-Host 'Restart Claude Desktop completely, then call rtk_status.' -ForegroundColor Yellow
Write-Host 'To enable diagnostics on a later reinstall, run Install.cmd with -EnableDiagnostics (or Install.ps1 -EnableDiagnostics).' -ForegroundColor DarkGray

if (-not $NoLaunch) {
    $running = Get-Process -Name 'Claude' -ErrorAction SilentlyContinue
    if ($running) {
        Write-Host 'Claude Desktop is already running. Close it completely and reopen it to load the new MCP server.' -ForegroundColor Yellow
    } else {
        $startApp = $null
        try { $startApp = Get-StartApps | Where-Object { $_.Name -match 'Claude' } | Select-Object -First 1 } catch { }
        if ($startApp -and $startApp.AppID) {
            Start-Process -FilePath (Join-Path $env:WINDIR 'explorer.exe') -ArgumentList "shell:AppsFolder\$($startApp.AppID)"
        } else {
            Write-Host 'Claude Desktop start shortcut was not found. Open Claude Desktop from the Start menu.' -ForegroundColor Yellow
        }
    }
}
