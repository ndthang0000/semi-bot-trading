# Two supervised loopback servers. No MT5 or execution worker.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (!(Split-Path $root -Leaf).EndsWith('-dev')) { throw 'DEV only' }
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
$triggers = @((New-ScheduledTaskTrigger -AtLogOn -User $user), (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)))
foreach ($part in 'API','UI') {
    $name = "SemiBotTrading-Analyst-DEV-$part"
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw "$name already registered" }
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $root -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSScriptRoot\run-analyst-dashboard.ps1`" -Part $part"
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Principal $principal -Settings $settings | Select-Object TaskName, State
    Start-ScheduledTask -TaskName $name
}
