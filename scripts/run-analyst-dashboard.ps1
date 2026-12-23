param([Parameter(Mandatory)][ValidateSet('API','UI')][string]$Part)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (!(Split-Path $root -Leaf).EndsWith('-dev')) { throw 'DEV only' }
Set-Location -LiteralPath $root
$port = if ($Part -eq 'API') { 8001 } else { 5174 }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { exit 0 }
$log = Join-Path $root "var\analyst-dashboard-$Part.log"
if ((Test-Path $log) -and (Get-Item $log).Length -gt 5MB) { Move-Item -LiteralPath $log -Destination "$log.old" -Force }
$env:EXECUTION_ENABLED='false'
$env:PYTHONUTF8='1'
if ($Part -eq 'API') {
    & .\.venv\Scripts\python.exe -m semi_bot_trading.cli serve-api --port 8001 --env .env.api *>> $log
} else {
    $env:VITE_API_PROXY_TARGET='http://127.0.0.1:8001'
    Set-Location frontend
    & node.exe node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5174 --strictPort *>> $log
}
exit $LASTEXITCODE
