#Requires -Version 5.1
<#
.SYNOPSIS
Write RELEASE_META.json during ECS deployment so Watchdog and telemetry share exact release SHA & backup pointers.
#>
param(
    [Parameter(Mandatory = $true)][string]$InstallDir,
    [Parameter(Mandatory = $true)][string]$ReleaseSha,
    [string]$BaselineReleaseSha = '',
    [string]$PreviousBackupDir = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$metaPath = Join-Path $InstallDir 'RELEASE_META.json'
if ([string]::IsNullOrWhiteSpace($BaselineReleaseSha) -and (Test-Path -LiteralPath $metaPath -PathType Leaf)) {
    try {
        $prev = Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($prev.release_sha) {
            $BaselineReleaseSha = [string]$prev.release_sha
        }
    } catch { }
}

$payload = [ordered]@{
    release_sha          = $ReleaseSha.Trim()
    baseline_release_sha = $BaselineReleaseSha.Trim()
    previous_backup_dir  = $PreviousBackupDir.Trim()
    deployed_at          = (Get-Date).ToUniversalTime().ToString('o')
}

$json = ($payload | ConvertTo-Json -Depth 4) + "`n"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($metaPath, $json, $utf8NoBom)
Write-Output "RELEASE_META_WRITTEN=$metaPath"
