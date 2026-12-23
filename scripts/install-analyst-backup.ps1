$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ((Split-Path -Leaf $Root) -eq 'semi-bot-trading') {
    $EnvironmentName = 'LIVE'
    $Python = (Resolve-Path "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\pythonw.exe").Path
} elseif ($Root.EndsWith('-dev')) {
    $EnvironmentName = 'DEV'
    $Python = (Resolve-Path "$Root\.venv\Scripts\pythonw.exe").Path
} else { throw "Unknown checkout" }
$Name = "SemiBotTrading-Analyst-Backup-$EnvironmentName"
$Action = New-ScheduledTaskAction -Execute $Python -WorkingDirectory $Root -Argument '-m scripts.analyst_ops backup'
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$Principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$Trigger = New-ScheduledTaskTrigger -Daily -At '05:30'
if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {throw "Backup task already exists"}
Register-ScheduledTask -TaskName $Name -Action $Action -Settings $Settings -Principal $Principal -Trigger $Trigger -Description 'Local SQLite Analyst backup and restore test only'
