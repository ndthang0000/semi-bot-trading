param(
    [string]$Terminal = "C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe",
    [string]$LiveDatabase = ""
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = (Resolve-Path (Join-Path $Root ".venv\Scripts\pythonw.exe")).Path
$Terminal = (Resolve-Path -LiteralPath $Terminal).Path
$Arguments = '-m semi_bot_trading.candle_sync --terminal "' + $Terminal + '"'
if ($LiveDatabase) {
    $LiveDatabase = (Resolve-Path -LiteralPath $LiveDatabase).Path
    $Arguments += ' --live-db "' + $LiveDatabase + '"'
}
$Action = New-ScheduledTaskAction -Execute $Python -Argument $Arguments -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 4)
$Principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$Name = "SemiBotTrading-CandleSync"
if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {
    throw "Task $Name already exists"
}
Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Description "Sync closed Exness XAUUSDm candles only. No order execution."
Start-ScheduledTask -TaskName $Name
