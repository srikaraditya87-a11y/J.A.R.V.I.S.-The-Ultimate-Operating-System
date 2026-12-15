# ==============================================================================
# J.A.R.V.I.S. — The Ultimate Operating System (v3.0)
# Bedrock Environment Doctor (Native Windows PowerShell)
# ==============================================================================
[CmdletBinding()]
param()

$ErrorActionPreference = "SilentlyContinue"

$script:Pass = 0
$script:Warn = 0
$script:Fail = 0

function Write-Status {
    param(
        [string]$Level,
        [string]$Label,
        [string]$Detail
    )
    $padded = $Label.PadRight(18)
    switch ($Level) {
        "OK"   { Write-Host "[OK]   $padded $Detail" -ForegroundColor Green;  $script:Pass++ }
        "WARN" { Write-Host "[WARN] $padded $Detail" -ForegroundColor Yellow; $script:Warn++ }
        "MISS" { Write-Host "[MISS] $padded $Detail" -ForegroundColor Red;    $script:Fail++ }
    }
}

function Test-CommandTool {
    param(
        [string]$Label,
        [string]$Command,
        [string]$VersionArg = "--version"
    )
    $cmdInfo = Get-Command $Command -ErrorAction SilentlyContinue
    if ($null -eq $cmdInfo) {
        Write-Status "MISS" $Label "NOT_INSTALLED ($Command not found in PATH)"
        return
    }
    try {
        $output = & $Command $VersionArg 2>&1 | Select-Object -First 1
        Write-Status "OK" $Label "$output"
    }
    catch {
        Write-Status "WARN" $Label "Found at $($cmdInfo.Source), failed version probe"
    }
}

Write-Host "=================================================================="
Write-Host " J.A.R.V.I.S. v3.0 — Windows Native Bedrock Diagnostic"
Write-Host "=================================================================="
Write-Host "Workspace: $(Get-Location)"
Write-Host ""

# 1. Core VCS & GitHub CLI
Test-CommandTool "git" "git" "--version"
Test-CommandTool "gh" "gh" "--version"

# 2. Docker
$dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
if ($null -ne $dockerCmd) {
    $dockerVer = (& docker --version 2>&1 | Select-Object -First 1)
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) {
        Write-Status "OK" "docker" "$dockerVer (daemon reachable)"
    }
    else {
        Write-Status "WARN" "docker" "$dockerVer (daemon not running)"
    }
}
else {
    Write-Status "MISS" "docker" "NOT_INSTALLED"
}

# 3. Python 3.12+ & uv
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if ($null -ne $pyCmd) {
    $pyVer = (& python --version 2>&1 | Select-Object -First 1)
    $pyCheck = & python -c "import sys; print(1 if sys.version_info >= (3, 12) else 0)" 2>$null
    if ($pyCheck -eq "1") {
        Write-Status "OK" "python" "$pyVer"
    }
    else {
        Write-Status "MISS" "python" "$pyVer found, requires >= 3.12"
    }
}
else {
    Write-Status "MISS" "python" "NOT_INSTALLED"
}

Test-CommandTool "uv" "uv" "--version"

# 4. Node.js & pnpm
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($null -ne $nodeCmd) {
    $nodeVer = (& node --version 2>&1 | Select-Object -First 1)
    Write-Status "OK" "node" "$nodeVer"
}
else {
    Write-Status "MISS" "node" "NOT_INSTALLED"
}

Test-CommandTool "pnpm" "pnpm" "--version"

# 5. Rust & Cargo
Test-CommandTool "rustc" "rustc" "--version"
Test-CommandTool "cargo" "cargo" "--version"

# 6. Native Windows Hardware Probes (Voice & Hologram Spatial Tracking)
Write-Host ""
Write-Host "--- Native Windows Hardware Endpoints ---"
try {
    $cameras = @(Get-CimInstance Win32_PnPEntity -ErrorAction Stop | Where-Object { $_.PNPClass -eq "Camera" -or $_.Service -eq "usbvideo" })
    if ($cameras.Count -gt 0) {
        Write-Status "OK" "win-cameras" "$($cameras.Count) camera endpoint(s) detected"
    }
    else {
        Write-Status "WARN" "win-cameras" "0 camera endpoints detected (spatial tracking requires webcam)"
    }
}
catch {
    Write-Status "WARN" "win-cameras" "Unable to query Win32_PnPEntity camera devices"
}

try {
    $audioEndpoints = @(Get-CimInstance Win32_SoundDevice -ErrorAction Stop)
    if ($audioEndpoints.Count -gt 0) {
        Write-Status "OK" "win-audio" "$($audioEndpoints.Count) audio endpoint(s) detected"
    }
    else {
        Write-Status "WARN" "win-audio" "0 audio endpoints detected (voice engine requires audio I/O)"
    }
}
catch {
    Write-Status "WARN" "win-audio" "Unable to query Win32_SoundDevice audio endpoints"
}

# 7. .env Configuration Check
Write-Host ""
if (Test-Path ".env") {
    Write-Status "OK" ".env" "Present in workspace root"
}
else {
    Write-Status "WARN" ".env" "NOT_CONFIGURED (copy .env.example to .env when ready)"
}

# 8. Git Status Check
$isGit = (& git rev-parse --is-inside-work-tree 2>$null)
if ($isGit -eq "true") {
    $branch = (& git rev-parse --abbrev-ref HEAD 2>$null)
    $dirtyCount = @(& git status --porcelain 2>$null).Count
    Write-Status "OK" "git-repo" "Branch: $branch | Uncommitted paths: $dirtyCount"
}
else {
    Write-Status "MISS" "git-repo" "Not inside a git repository"
}

Write-Host ""
Write-Host "Summary: $($script:Pass) OK | $($script:Warn) WARN | $($script:Fail) MISSING"
if ($script:Fail -gt 0) {
    exit 1
}
exit 0
