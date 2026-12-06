<#
.SYNOPSIS
Zero-clone remote installer for SPARK (Windows PowerShell).

.DESCRIPTION
Bootstraps uv if missing and installs SPARK globally via `uv tool install`
from the GitHub HTTPS archive (no git or pre-installed Python required).
Supports both `irm <url>/install.ps1 | iex` (configured via env vars) and
direct invocation with `-Mode core|ml -Ref <branch-or-tag>`.
#>
param(
    [ValidateSet("core", "ml")]
    [string]$Mode = $(if ($env:SPARK_MODE) { $env:SPARK_MODE.ToLowerInvariant() } else { "core" }),
    [string]$Ref = $(if ($env:SPARK_REF) { $env:SPARK_REF } else { "main" })
)

$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/AaradhyaDT/SPARK"
if ($Ref -match "^refs/") {
    $ArchiveUrl = "$RepoUrl/archive/$Ref.zip"
} else {
    $HeadUrl = "$RepoUrl/archive/refs/heads/$Ref.zip"
    $TagUrl = "$RepoUrl/archive/refs/tags/$Ref.zip"
    try {
        Invoke-WebRequest -Uri $HeadUrl -Method Head -UseBasicParsing -ErrorAction Stop | Out-Null
        $ArchiveUrl = $HeadUrl
    } catch {
        try {
            Invoke-WebRequest -Uri $TagUrl -Method Head -UseBasicParsing -ErrorAction Stop | Out-Null
            $ArchiveUrl = $TagUrl
        } catch {
            throw "Ref '$Ref' was not found as a branch or tag in $RepoUrl."
        }
    }
}

Write-Host "==================================================================" -ForegroundColor Cyan
Write-Host " SPARK Remote Installer (Windows) - Mode: $Mode (Ref: $Ref)" -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor Cyan

function Add-UvUserPaths {
    $homeDir = if ($env:USERPROFILE) { $env:USERPROFILE } elseif ($env:HOME) { $env:HOME } else { $HOME }
    if (-not $homeDir) {
        return
    }
    $pathSep = [string][System.IO.Path]::PathSeparator
    $candidates = @(
        (Join-Path (Join-Path $homeDir ".local") "bin"),
        (Join-Path (Join-Path $homeDir ".cargo") "bin")
    )
    foreach ($dir in $candidates) {
        $currentEntries = if ($env:PATH) { $env:PATH.Split($pathSep) } else { @() }
        if ((Test-Path $dir) -and (-not ($currentEntries -contains $dir))) {
            $env:PATH = if ($env:PATH) { "$dir$pathSep$env:PATH" } else { $dir }
        }
    }
}

Add-UvUserPaths

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[*] uv not found. Installing Astral uv..." -ForegroundColor Yellow
    Invoke-RestMethod "https://astral.sh/uv/install.ps1" | Invoke-Expression
    Add-UvUserPaths
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw "uv installation succeeded, but 'uv' is not on PATH. Restart PowerShell and re-run."
    }
} else {
    Write-Host "[*] Found uv: $((Get-Command uv).Source)" -ForegroundColor Green
}

function Invoke-SparkToolInstall {
    param([string]$Extras)
    $pkg = if ($Extras) { "spark[$Extras]" } else { "spark" }
    $spec = "$pkg @ $ArchiveUrl"
    Write-Host "[*] Installing $spec ..." -ForegroundColor Cyan
    & uv tool install --force --python ">=3.11" $spec | Out-Host
    return $LASTEXITCODE
}

if ($Mode -eq "ml") {
    $code = Invoke-SparkToolInstall -Extras "ml"
    if ($code -ne 0) {
        throw "SPARK ML installation (spark[ml]) failed with exit code $code. Retry with -Mode core for gateway-only installation."
    }
} else {
    $code = Invoke-SparkToolInstall -Extras ""
    if ($code -ne 0) {
        throw "SPARK installation failed with exit code $code."
    }
}

Write-Host "[*] Updating shell PATH configuration via 'uv tool update-shell'..." -ForegroundColor Cyan
& uv tool update-shell | Out-Null
Add-UvUserPaths

Write-Host "[*] Verifying spark CLI..." -ForegroundColor Cyan
& spark --help | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "spark CLI verification failed. Ensure %USERPROFILE%\.local\bin is in PATH."
}

Write-Host ""
Write-Host "[OK] SPARK installed cleanly." -ForegroundColor Green
Write-Host "     Check environment:    spark status"
Write-Host "     Run replay gateway:   spark gateway --mode replay"
Write-Host "     Launch REST server:   spark server"
