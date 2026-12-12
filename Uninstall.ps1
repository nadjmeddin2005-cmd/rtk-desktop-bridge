[CmdletBinding()]
param([switch]$RemoveProgramFiles)
$ErrorActionPreference = 'Stop'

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

$Legacy = Join-Path $env:APPDATA 'Claude\claude_desktop_config.json'
$ConfigPaths = @($Legacy)
try {
    $package = Get-AppxPackage -Name Claude -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($package) { $ConfigPaths += (Join-Path $env:LOCALAPPDATA "Claude-Data\$($package.PackageFamilyName)\claude_desktop_config.json") }
} catch { }

$removed = @()
foreach ($path in ($ConfigPaths | Select-Object -Unique)) {
    if (-not (Test-Path $path -PathType Leaf)) { continue }
    try { $config = ConvertTo-Hashtable (Get-Content $path -Raw | ConvertFrom-Json) }
    catch { Write-Warning "Skipping invalid JSON: $path"; continue }
    if ($config.mcpServers -and $config.mcpServers.ContainsKey('rtk-desktop')) {
        $backup = "$path.bak-uninstall-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
        Copy-Item $path $backup -Force
        $config.mcpServers.Remove('rtk-desktop')
        $json = $config | ConvertTo-Json -Depth 100
        [System.IO.File]::WriteAllText($path, $json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
        $removed += $path
    }
}

Write-Host 'RTK Desktop MCP registration removed.' -ForegroundColor Green
if ($removed.Count) { Write-Host ($removed -join "`n") }
$InstallDir = Join-Path $env:LOCALAPPDATA 'RTK\ClaudeDesktopBridge'
if ($RemoveProgramFiles -and (Test-Path $InstallDir)) {
    $running = Get-Process -Name 'Claude' -ErrorAction SilentlyContinue
    if ($running) { throw 'Close Claude Desktop before removing installed program files.' }
    foreach ($relative in @('runtime', 'bridge')) {
        $target = Join-Path $InstallDir $relative
        if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    }
    Write-Host 'Runtime and Bridge program files removed. Configuration and user data were retained.' -ForegroundColor Green
} else {
    Write-Host "Installed files and local data were kept at: $InstallDir" -ForegroundColor Yellow
    Write-Host 'To remove only runtime and bridge program files, run: .\Uninstall.ps1 -RemoveProgramFiles'
}
Write-Host 'Restart Claude Desktop.'
