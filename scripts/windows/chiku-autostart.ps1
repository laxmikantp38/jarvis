<#
.SYNOPSIS
  Registers per-user Scheduled Tasks so the Chiku bridge and Tailscale Serve start at Windows logon.

.DESCRIPTION
  Two tasks, both "At log on" for the current user, no admin rights needed:
    GHUMR-Chiku-Bridge          runs the bridge (chiku_bridge.py) with the project's venv python
    GHUMR-Chiku-TailscaleServe  runs `tailscale serve --bg 8765` (private HTTPS to the bridge)

  The assistant itself is NOT started here: the desktop app (aos.desktop) already opens it at
  login and relaunches it if it dies. A second launcher caused a Telegram 409 conflict before.

  The bridge token is never stored in a task. chiku_bridge.py reads CHIKU_BRIDGE_TOKEN from the
  user's environment, which a logon task inherits. This script only checks that it is set (it
  never prints the value). Set it once, yourself:
      [Environment]::SetEnvironmentVariable('CHIKU_BRIDGE_TOKEN', '<your token>', 'User')

  Safe to run again: existing tasks of the same names are replaced. Use Serve, never Funnel.

.PARAMETER Remove
  Unregister both tasks (and nothing else).

.PARAMETER ReplaceOld
  Also unregister older tasks that start the bridge another way (for example through
  start-bridge.ps1, which used the Microsoft Store python stub).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File D:\projects\jarvis\scripts\windows\chiku-autostart.ps1
  powershell -ExecutionPolicy Bypass -File D:\projects\jarvis\scripts\windows\chiku-autostart.ps1 -Remove
#>
[CmdletBinding()]
param(
  [switch]$Remove,
  [switch]$ReplaceOld,
  [string]$BridgeDir = 'D:\projects\jarvis-bridge-kit',
  [string]$Python = 'D:\projects\jarvis\.venv\Scripts\python.exe',
  [int]$Port = 8765
)

$ErrorActionPreference = 'Stop'
$BridgeTask = 'GHUMR-Chiku-Bridge'
$ServeTask = 'GHUMR-Chiku-TailscaleServe'

function Remove-TaskIfThere([string]$name) {
  if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Host "removed task $name"
  }
}

if ($Remove) {
  Remove-TaskIfThere $BridgeTask
  Remove-TaskIfThere $ServeTask
  Write-Host 'done. The bridge and Tailscale Serve will no longer start at logon.'
  return
}

# --- checks (nothing is changed until all pass) -----------------------------------------------
if ($Python -like '*WindowsApps*') { throw "Refusing the Microsoft Store python stub: $Python" }
if (-not (Test-Path $Python)) { throw "python not found: $Python (use the project's .venv)" }
$bridge = Join-Path $BridgeDir 'chiku_bridge.py'
if (-not (Test-Path $bridge)) { throw "bridge not found: $bridge" }

$tailscale = (Get-Command tailscale -ErrorAction SilentlyContinue).Source
if (-not $tailscale) {
  $fallback = 'C:\Program Files\Tailscale\tailscale.exe'
  if (Test-Path $fallback) { $tailscale = $fallback }
}
if (-not $tailscale) { Write-Warning 'tailscale was not found: only the bridge task will be registered.' }

$token = [Environment]::GetEnvironmentVariable('CHIKU_BRIDGE_TOKEN', 'User')
if (-not $token) {
  Write-Warning 'CHIKU_BRIDGE_TOKEN is not set in your User environment: the bridge will refuse to start until it is.'
}

# --- older ways of starting the bridge --------------------------------------------------------
$older = Get-ScheduledTask | Where-Object {
  $_.TaskName -notin @($BridgeTask, $ServeTask) -and
  (($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' ') -match 'chiku_bridge|start-bridge'
}
foreach ($task in $older) {
  if ($ReplaceOld) { Remove-TaskIfThere $task.TaskName }
  else { Write-Warning "another task also starts the bridge: '$($task.TaskName)'. Re-run with -ReplaceOld to remove it." }
}

# --- the tasks --------------------------------------------------------------------------------
$user = "$env:USERDOMAIN\$env:USERNAME"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

$bridgeAction = New-ScheduledTaskAction -Execute $Python -Argument "`"$bridge`"" -WorkingDirectory $BridgeDir
Register-ScheduledTask -TaskName $BridgeTask -Action $bridgeAction -Trigger $trigger `
  -Principal $principal -Settings $settings -Force `
  -Description 'Chiku bridge (127.0.0.1 only); reads CHIKU_BRIDGE_TOKEN from the user environment' | Out-Null
Write-Host "registered $BridgeTask  ($Python $bridge)"

if ($tailscale) {
  $delayed = New-ScheduledTaskTrigger -AtLogOn -User $user
  $delayed.Delay = 'PT30S'  # let the Tailscale service come up first
  $serveAction = New-ScheduledTaskAction -Execute $tailscale -Argument "serve --bg $Port"
  Register-ScheduledTask -TaskName $ServeTask -Action $serveAction -Trigger $delayed `
    -Principal $principal -Settings $settings -Force `
    -Description 'Private HTTPS (tailnet only, never Funnel) in front of the Chiku bridge' | Out-Null
  Write-Host "registered $ServeTask  ($tailscale serve --bg $Port)"
}

Write-Host ''
Write-Host 'Done. Nothing was started now; both run at your next logon. To start them now:'
Write-Host "  Start-ScheduledTask -TaskName $BridgeTask"
if ($tailscale) { Write-Host "  Start-ScheduledTask -TaskName $ServeTask" }
Write-Host 'To undo:  chiku-autostart.ps1 -Remove'
