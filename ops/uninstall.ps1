# Stops and removes the background task. Data and results in data\ stay.
param([string]$Name = "PropFinder", [switch]$Quiet)
$ErrorActionPreference = "Stop"
$task = Get-ScheduledTask -TaskPath "\" -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -eq $Name }
if ($task) {
    Stop-ScheduledTask -TaskName $Name
    Unregister-ScheduledTask -TaskName $Name -Confirm:$false
}
if (-not $Quiet) { Write-Output "Removed $Name." }
