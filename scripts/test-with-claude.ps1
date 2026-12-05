# Testing only: starts the AIRouter stand-in (answered by Claude, see airouter-standin.py) and
# restarts Mavo pointed at it, so tests spend no AIRouter credit. Your models, keys and agents
# stay exactly as they are. To go back to the real AIRouter, run start-mavo.ps1 -Restart.
param([int]$Port = 8787, [string]$Model = "sonnet")

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot "backend\.venv\Scripts\python.exe"
$Log = Join-Path $env:TEMP "mavo-airouter-standin.log"

$listening = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if (-not $listening) {
    Start-Process -FilePath $Python -ArgumentList @((Join-Path $PSScriptRoot "airouter-standin.py"), "--port", $Port, "--model", $Model) `
        -RedirectStandardOutput $Log -RedirectStandardError "$Log.err" -WindowStyle Hidden
    Write-Host "AIRouter stand-in starting on port $Port (Claude $Model). Its log: $Log"
} else {
    Write-Host "AIRouter stand-in already running on port $Port."
}

$env:MAVO_AIROUTER_URL = "http://127.0.0.1:$Port/v1"
& (Join-Path $PSScriptRoot "start-mavo.ps1") -Restart
