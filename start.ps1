param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:HF_HOME = Join-Path $PSScriptRoot 'data\models\huggingface'
$env:HF_HUB_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MODELS = Join-Path $PSScriptRoot 'data\models\ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
if (Test-Path 'tools\ollama\ollama.exe') {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 | Out-Null }
    catch {
        Start-Process -FilePath (Join-Path $PSScriptRoot 'tools\ollama\ollama.exe') -ArgumentList 'serve' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $PSScriptRoot 'ollama.log') -RedirectStandardError (Join-Path $PSScriptRoot 'ollama-error.log')
    }
}
if (-not (Test-Path '.venv\Scripts\python.exe')) { throw 'Missing .venv. Follow README.md.' }
if (-not (Test-Path 'frontend\dist\index.html')) { throw 'Run npm.cmd --prefix frontend run build first.' }
while (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { $Port++ }
Write-Host "GraphRAG: http://127.0.0.1:$Port"
& '.venv\Scripts\python.exe' -m uvicorn backend.main:app --host 127.0.0.1 --port $Port
