# Registers a daily Windows scheduled task that runs the paper-trading bot. Run once, in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_paper.ps1            # every day at 10:00
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_paper.ps1 -Time 11:30
# 10:00 New York time is after the UTC day has closed and while the US stock market is open (weekdays), so a
# switch into or out of SPY completes in the same run. A run missed while the laptop was off or asleep runs
# as soon as it is back. Output is appended to data\paper_run.log.
# Remove it with: Unregister-ScheduledTask -TaskName "halving paper trading"
param([string]$Time = "10:00")

$root = Split-Path -Parent $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "cmd.exe" -WorkingDirectory $root `
    -Argument '/c ".venv\Scripts\python.exe -m halving.paper run >> data\paper_run.log 2>&1"'
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "halving paper trading" -Action $action -Trigger $trigger -Settings $settings -Force
Write-Host "Scheduled daily at $Time (local time) in $root"
