#!/usr/bin/env bash
# ==============================================================================
# J.A.R.V.I.S. — The Ultimate Operating System (v3.0)
# Bedrock Environment Doctor (WSL / Linux)
# ==============================================================================
set -u

PASS=0
WARN=0
FAIL=0

ok() {
    printf "[OK]   %-16s %s\n" "$1" "$2"
    PASS=$((PASS + 1))
}

warn() {
    printf "[WARN] %-16s %s\n" "$1" "$2"
    WARN=$((WARN + 1))
}

missing() {
    printf "[MISS] %-16s %s\n" "$1" "$2"
    FAIL=$((FAIL + 1))
}

check_cmd() {
    local label="$1"
    local cmd="$2"
    local version_flag="${3:---version}"
    if command -v "$cmd" >/dev/null 2>&1; then
        local ver
        ver="$("$cmd" "$version_flag" 2>&1 | head -n 1)"
        ok "$label" "$ver"
    else
        missing "$label" "NOT_INSTALLED ($cmd not found in PATH)"
    fi
}

echo "=================================================================="
echo " J.A.R.V.I.S. v3.0 — Linux / WSL Bedrock Diagnostic"
echo "=================================================================="
echo "Workspace: $(pwd)"
echo ""

# 1. Core VCS & GitHub CLI
check_cmd "git" "git" "--version"
check_cmd "gh" "gh" "--version"

# 2. Container Runtime
if command -v docker >/dev/null 2>&1; then
    DOCKER_VER="$(docker --version 2>&1 | head -n 1)"
    if docker info >/dev/null 2>&1; then
        ok "docker" "$DOCKER_VER (daemon reachable)"
    else
        warn "docker" "$DOCKER_VER (daemon not running or permission denied)"
    fi
else
    missing "docker" "NOT_INSTALLED (docker not found in PATH)"
fi

# 3. Python 3.12+ & uv
PYTHON_BIN=""
if command -v python3.12 >/dev/null 2>&1; then
    PYTHON_BIN="python3.12"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
fi

if [ -n "$PYTHON_BIN" ]; then
    PY_VER="$("$PYTHON_BIN" --version 2>&1)"
    PY_MAJOR="$("$PYTHON_BIN" -c 'import sys; print(sys.version_info.major)')"
    PY_MINOR="$("$PYTHON_BIN" -c 'import sys; print(sys.version_info.minor)')"
    if [ "$PY_MAJOR" -gt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -ge 12 ]; }; then
        ok "python" "$PY_VER ($PYTHON_BIN)"
    else
        missing "python" "$PY_VER found, requires >= 3.12"
    fi
else
    missing "python" "NOT_INSTALLED (python3 not found)"
fi

check_cmd "uv" "uv" "--version"

# 4. Node.js & pnpm
if command -v node >/dev/null 2>&1; then
    NODE_VER="$(node --version 2>&1)"
    NODE_MAJOR="${NODE_VER#v}"
    NODE_MAJOR="${NODE_MAJOR%%.*}"
    if [ "${NODE_MAJOR:-0}" -ge 20 ] 2>/dev/null; then
        ok "node" "$NODE_VER"
    else
        warn "node" "$NODE_VER (recommended >= v20)"
    fi
else
    missing "node" "NOT_INSTALLED (node not found in PATH)"
fi

check_cmd "pnpm" "pnpm" "--version"

# 5. Rust & Cargo
check_cmd "rustc" "rustc" "--version"
check_cmd "cargo" "cargo" "--version"

# 6. .env Configuration Check (Zero-Mock Law: report NOT_CONFIGURED if absent)
echo ""
if [ -f ".env" ]; then
    ok ".env" "Present in workspace root"
else
    warn ".env" "NOT_CONFIGURED (copy .env.example to .env when ready)"
fi

# 7. Git Status Check
echo ""
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo 'unknown')"
    DIRTY_COUNT="$(git status --porcelain | wc -l | tr -d ' ')"
    ok "git-repo" "Branch: $BRANCH | Uncommitted paths: $DIRTY_COUNT"
else
    missing "git-repo" "Not inside a git repository"
fi

echo ""
echo "Summary: $PASS OK | $WARN WARN | $FAIL MISSING"
if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
