<#
.SYNOPSIS
  Sets the assistant up on Windows. Safe to run again: it only does what is missing.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
  powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1 -Autostart
#>
[CmdletBinding()]
param([switch]$Autostart)

$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')

function Invoke-Step([string]$program, [string[]]$arguments) {
  & $program @arguments
  if ($LASTEXITCODE -ne 0) { throw "$program $($arguments -join ' ') failed ($LASTEXITCODE)" }
}

Invoke-Step 'python' @('run.py', '--setup-only')
$py = '.venv\Scripts\python.exe'
Write-Host '  the app window, the Telegram account and calls ...'
Invoke-Step $py @('-m', 'pip', 'install', '--quiet', '-e', '.[app]', 'kurigram', 'py-tgcalls')
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
  Write-Host '  calls also need FFmpeg: winget install Gyan.FFmpeg'
}
if ($Autostart) {
  Invoke-Step $py @('run.py', '--install-autostart')
  Invoke-Step $py @('run.py', 'app', '--install')
}
Write-Host '  ready. Start it with: scripts\windows\start.ps1'
