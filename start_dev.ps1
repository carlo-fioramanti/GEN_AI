<#
.SYNOPSIS
    Avvia localmente backend FastAPI (porta 8000) e frontend Vite/React (porta 5173) per AgentDebate.
.EXAMPLE
    .\start_dev.ps1
#>

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendPython = Join-Path $Root "backend\.venv\Scripts\python.exe"

if (-not (Test-Path $BackendPython)) {
    Write-Host "[AgentDebate] Virtualenv backend non trovato. Creo backend\.venv e installo dipendenze..." -ForegroundColor Yellow
    python -m venv (Join-Path $Root "backend\.venv")
    & $BackendPython -m pip install -r (Join-Path $Root "backend\requirements.txt")
}

if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
    Write-Host "[AgentDebate] node_modules non trovato. Eseguo npm install in frontend..." -ForegroundColor Yellow
    Push-Location (Join-Path $Root "frontend")
    npm install
    Pop-Location
}

Write-Host "[AgentDebate] Avvio backend FastAPI su http://localhost:8000 (API docs: http://localhost:8000/docs)" -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $BackendPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
    -WorkingDirectory (Join-Path $Root "backend") `
    -PassThru

Write-Host "[AgentDebate] Avvio frontend React/Vite su http://localhost:5173" -ForegroundColor Green
try {
    Push-Location (Join-Path $Root "frontend")
    npm run dev
} finally {
    Pop-Location
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "[AgentDebate] Arresto backend FastAPI..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
