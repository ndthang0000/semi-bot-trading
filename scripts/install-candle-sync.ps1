param(
    [string]$Terminal = "C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe"
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Live = (Split-Path -Leaf $Root) -eq "semi-bot-trading"
$Python = if ($Live) {
    (Resolve-Path "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\pythonw.exe").Path
} else {
    (Resolve-Path (Join-Path $Root ".venv\Scripts\pythonw.exe")).Path
}
$Terminal = (Resolve-Path -LiteralPath $Terminal).Path
$Arguments = '-m semi_bot_trading.candle_sync --terminal "' + $Terminal + '"'
$Action = New-ScheduledTaskAction -Execute $Python -Argument $Arguments -WorkingDirectory $Root
# H4/D1 should close before the Analyst check at minute 03, 08, ...
$Now = Get-Date
$Next = $Now.Date.AddHours($Now.Hour).AddMinutes(5 * [Math]::Floor($Now.Minute / 5) + $(if ($Live) { 2 } else { 1 }))
if ($Next -le $Now) { $Next = $Next.AddMinutes(5) }
$Trigger = New-ScheduledTaskTrigger -Once -At $Next -RepetitionInterval (New-TimeSpan -Minutes 5)
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 4)
$Principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$Name = if ($Live) { "SemiBotTrading-CandleSync-LIVE" } else { "SemiBotTrading-CandleSync" }
if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {
    throw "Task $Name already exists"
}
Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Description "Sync closed Exness XAUUSDm candles only. No order execution."
Start-ScheduledTask -TaskName $Name
