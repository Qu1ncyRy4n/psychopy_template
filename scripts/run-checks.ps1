<#
.SYNOPSIS
    Run the cclab-rig off-rig check battery on Windows and write a report.

.DESCRIPTION
    A thin launcher. Every check lives in scripts/selfcheck.py, which runs on
    any platform and is tested before it ships; this file only locates uv,
    syncs the environment, and hands over. Keeping the logic out of PowerShell
    is deliberate -- a .ps1 cannot be tested from the Linux dev box, so it is
    kept small enough to read in one go.

.PARAMETER Rig
    Path to a real cfg/*.txt. Adds non-destructive rig checks: driver
    presence, config parsing, and the event-code table. It does NOT pulse a
    line or open a valve -- those need a person watching the hardware and stay
    manual steps in docs/TESTING.md.

.PARAMETER SkipTypes
    Skip mypy and pyright. They are platform-independent, so this is a
    reasonable way to shorten a re-run.

.PARAMETER NoSync
    Skip 'uv sync'. Use when the environment is known good and you want speed.

.EXAMPLE
    .\scripts\run-checks.ps1

.EXAMPLE
    .\scripts\run-checks.ps1 -Rig C:\cclab\cclab-matlab-tools\cfg\rig-right.txt
#>
[CmdletBinding()]
param(
    [string] $Rig,
    [switch] $SkipTypes,
    [switch] $NoSync
)

# Stop on anything unexpected; a half-run report is worse than none.
$ErrorActionPreference = 'Stop'

# Resolve the repo root from this script's own location, so the script works
# regardless of the working directory it was invoked from.
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host ''
Write-Host '=================================================================='
Write-Host ' cclab-rig checks'
Write-Host " repo: $RepoRoot"
Write-Host '=================================================================='

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host ''
    Write-Host 'uv was not found on PATH.' -ForegroundColor Red
    Write-Host 'Install it with:'
    Write-Host '  powershell -c "irm https://astral.sh/uv/install.ps1 | iex"'
    Write-Host 'then open a new terminal so PATH is picked up.'
    exit 1
}

if (-not $NoSync) {
    Write-Host ''
    Write-Host 'Syncing the environment (uv sync)...'
    # --locked would be correct on a rig, but it fails outright if the lock
    # does not cover this platform, which is itself worth discovering rather
    # than being blocked by. Plain sync reports the difference and continues.
    uv sync
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'uv sync failed. Nothing below would be meaningful.' -ForegroundColor Red
        exit 1
    }
}

$checkArgs = @('run', 'python', 'scripts/selfcheck.py')
if ($SkipTypes) { $checkArgs += '--skip-types' }
if ($Rig)       { $checkArgs += @('--rig', $Rig) }

Write-Host ''
& uv @checkArgs
$status = $LASTEXITCODE

Write-Host ''
if ($status -eq 0) {
    Write-Host 'All checks passed.' -ForegroundColor Green
} else {
    Write-Host 'Some checks failed -- see the report above and in reports\.' -ForegroundColor Yellow
}
Write-Host 'The report is a markdown file in reports\. Commit it, or paste it back.'
Write-Host ''

exit $status
