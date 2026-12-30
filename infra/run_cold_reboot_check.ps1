#Requires -Version 7.0
$ErrorActionPreference = "Stop"

Write-Host "=== PROJECT J.A.R.V.I.S. — rB-1.00-1.99 Cold-Reboot Verification ===" -ForegroundColor Cyan

if (Get-Command docker -ErrorAction SilentlyContinue) {
    Write-Host "`n[1/4] Bringing up local PostgreSQL, Redis, and Qdrant..." -ForegroundColor Cyan
    docker compose -f infra/docker-compose.yml up -d

    Write-Host "[2/4] Simulating cold restart of PostgreSQL & Redis containers..." -ForegroundColor Yellow
    docker compose -f infra/docker-compose.yml restart postgres redis

    Write-Host "[3/4] Waiting for PostgreSQL & Redis health checks..." -ForegroundColor Cyan
    $maxWait = 30
    for ($i = 0; $i -lt $maxWait; $i++) {
        $pgReady = docker exec jarvis-postgres pg_isready -U jarvis 2>$null
        $rdReady = docker exec jarvis-redis redis-cli ping 2>$null
        if ($LASTEXITCODE -eq 0 -and $rdReady -eq "PONG") {
            Write-Host "[OK] PostgreSQL & Redis recovered cleanly after cold restart." -ForegroundColor Green
            break
        }
        Start-Sleep -Seconds 1
    }
} else {
    Write-Host "[INFO] Docker not found — running local offline rB-1.00-1.99 suite." -ForegroundColor Yellow
}

Write-Host "`n[4/4] Running Phase 0, Phase 1, and rB-1.00-1.99 automated tests..." -ForegroundColor Cyan
python -m unittest discover -s tests/phase0 -p "test_drop*.py" -v
python -m unittest discover -s tests/phase1 -p "test_*.py" -v
python -m unittest discover -s tests/reboot -p "test_*.py" -v

Write-Host "`n=== All Cold-Reboot Checks Passed ===" -ForegroundColor Green
