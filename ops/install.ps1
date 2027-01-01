# Keeps PropFinder running in the background: starts at logon and now. Safe to run again.
param([string]$Name = "PropFinder", [switch]$NoStart)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { throw "Missing $python. See README.md, section Install." }

& (Join-Path $PSScriptRoot "uninstall.ps1") -Name $Name -Quiet
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $python -Argument "-m propfinder run" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
# Interactive and not elevated: it has to share the desktop session with the MT5 terminal.
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 7
Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description "Finds and follows trading methods (demo only)" | Out-Null
if (-not $NoStart) { Start-ScheduledTask -TaskName $Name }
Write-Output "Installed $Name. Page: http://127.0.0.1:8787"
