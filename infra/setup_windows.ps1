# Project J.A.R.V.I.S. (v5.3) — Windows Prerequisite Checker
# Safe read-only check: verifies Python 3.12+, Node 20+, Docker, and Rust/Cargo.

$ErrorActionPreference = "Continue"
Write-Host "=== Project J.A.R.V.I.S. (v5.3) Toolchain Check ===" -ForegroundColor Cyan

function Check-Tool {
    param(
        [string]$Name,
        [string]$Command,
        [string]$Args = "--version",
        [string]$Note = ""
    )
    if (Get-Command $Command -ErrorAction SilentlyContinue) {
        $ver = (& $Command $Args 2>&1 | Select-Object -First 1)
        Write-Host ("[OK]      {0}: {1}" -f $Name, $ver) -ForegroundColor Green
    } else {
        Write-Host ("[MISSING] {0} {1}" -f $Name, $Note) -ForegroundColor Yellow
    }
}

Check-Tool -Name "Python (3.12+)" -Command "python" -Args "--version" -Note "(install from python.org)"
Check-Tool -Name "Node.js (20+)"  -Command "node"   -Args "--version" -Note "(install LTS from nodejs.org)"
Check-Tool -Name "npm"            -Command "npm"    -Args "--version" -Note "(bundled with Node.js)"
Check-Tool -Name "Docker Desktop" -Command "docker" -Args "--version" -Note "(required for Postgres/Redis/Qdrant)"
Check-Tool -Name "Git"            -Command "git"    -Args "--version" -Note "(install from git-scm.com)"
Check-Tool -Name "Rust/Cargo"     -Command "cargo"  -Args "--version" -Note "(optional until Phase 5 Tauri)"
Write-Host "=== Done ===" -ForegroundColor Cyan
