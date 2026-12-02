param(
    [Parameter(Mandatory=$true)]
    [string]$PythonPath,
    [switch]$EnableDemoAgent
)

if (-not $EnableDemoAgent) {
    Write-Output "LIVE Codex Demo agent is disabled by default."
    exit 0
}

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$Package = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1
if (-not $Package) {
    throw "Codex Desktop is not installed for this Windows user"
}
$Codex = Join-Path $Package.InstallLocation "app\resources\codex.exe"
$StdoutLog = Join-Path $Root "var\CodexAgent.home.out.log"
$StderrLog = Join-Path $Root "var\CodexAgent.home.err.log"
foreach ($Log in @($StdoutLog, $StderrLog)) {
    if ((Test-Path -LiteralPath $Log) -and (Get-Item -LiteralPath $Log).Length -ge 10MB) {
        Move-Item -LiteralPath $Log -Destination "$Log.1" -Force
    }
}
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONUTF8 = "1"
$ErrorActionPreference = "Continue"
& $PythonPath -m semi_bot_trading.line_reaction_runner --watch --arm-demo --interval-minutes 30 --api-url http://127.0.0.1:8000 --codex $Codex 1>> $StdoutLog 2>> $StderrLog
exit $LASTEXITCODE
