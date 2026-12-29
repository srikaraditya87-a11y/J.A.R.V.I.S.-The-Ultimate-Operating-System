#Requires -Version 7.0
$ErrorActionPreference = "Stop"

Write-Host "=== PROJECT J.A.R.V.I.S. (v5.3) — Phase 0 Windows Preflight ===" -ForegroundColor Cyan

function Test-Tool($Name, $Cmd) {
    try {
        $ver = Invoke-Expression $Cmd 2>&1 | Select-Object -First 1
        Write-Host "[OK]   $Name -> $ver" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "[MISS] $Name is not installed or not in PATH." -ForegroundColor Yellow
        return $false
    }
}

$okPy     = Test-Tool "Python 3.12+" "python --version"
$okNode   = Test-Tool "Node.js 20+"  "node --version"
$okDocker = Test-Tool "Docker"       "docker --version"
$okRust   = Test-Tool "Rust/Cargo (needed in Phase 5)" "cargo --version"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[INFO] Created .env from .env.example — remember to set JARVIS_MASTER_KEY." -ForegroundColor Cyan
}

if ($okPy) {
    Write-Host "`nInstalling Layer 0 Python contracts..." -ForegroundColor Cyan
    pip install -e packages/contracts
    python -c "import jarvis_contracts as jc; print('[OK] Python contracts loaded:', len(jc.__all__), 'symbols')"
}

if ($okNode) {
    Write-Host "`nTypechecking Layer 0 TypeScript contracts..." -ForegroundColor Cyan
    Push-Location packages/contracts-ts
    npm install --silent
    npm run typecheck
    Pop-Location
    Write-Host "[OK] TypeScript contracts compiled cleanly." -ForegroundColor Green
}

if ($okDocker) {
    Write-Host "`nStarting local Postgres (pgvector), Redis, and Qdrant..." -ForegroundColor Cyan
    docker compose -f infra/docker-compose.yml up -d
    docker compose -f infra/docker-compose.yml ps
}

Write-Host "`n=== Phase 0 Preflight Complete ===" -ForegroundColor Cyan
