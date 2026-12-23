param([switch]$ProbeOnly)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ((Split-Path -Leaf $Root) -ne "semi-bot-trading") { throw "LIVE checkout required" }
$Python = (Resolve-Path (Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\pythonw.exe")).Path
$User = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Name = "SemiBotTrading-Analyst-LIVE"
if ($ProbeOnly) { $Name += "-Probe" }
if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) { throw "Task $Name already exists" }
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$Mode = if ($ProbeOnly) { "--probe" } else { "--tick" }
$Action = New-ScheduledTaskAction -Execute $Python -WorkingDirectory $Root -Argument "-m semi_bot_trading.market_analyst.schedule $Mode"
$Params = @{
    TaskName = $Name
    Action = $Action
    Principal = $Principal
    Settings = $Settings
    Description = "LIVE XAUUSDm market research only. No execution or Telegram."
}
if (!$ProbeOnly) {
    $Now = Get-Date
    $Next = $Now.Date.AddHours($Now.Hour).AddMinutes(5 * [Math]::Floor($Now.Minute / 5) + 3)
    if ($Next -le $Now) { $Next = $Next.AddMinutes(5) }
    $Params.Trigger = New-ScheduledTaskTrigger -Once -At $Next -RepetitionInterval (New-TimeSpan -Minutes 5)
}
Register-ScheduledTask @Params | Select-Object TaskName,State
try {
    Start-ScheduledTask -TaskName $Name
    if ($ProbeOnly) {
        $deadline = (Get-Date).AddMinutes(1)
        do {
            Start-Sleep -Seconds 2
            $Info = Get-ScheduledTaskInfo -TaskName $Name
        } while ($Info.LastTaskResult -in @(267009,267011) -and (Get-Date) -lt $deadline)
        if ($Info.LastTaskResult -ne 0) { throw "Probe failed ($($Info.LastTaskResult))" }
        Get-Content (Join-Path $Root "var\market-analyst-probe.json")
    }
} finally {
    if ($ProbeOnly) { Unregister-ScheduledTask -TaskName $Name -Confirm:$false }
}
