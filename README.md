# Project J.A.R.V.I.S. (v5.3) — The Ultimate Operating System

A modular, local-first, 7-layer agentic operating system blueprint with strict downward dependency rules, cold-reboot idempotency, multi-wake-word voice intelligence, 25 Principal Agents, and a holographic Command Deck HUD.

## Architecture Overview (7-Layer Kernel)

```text
LAYER 6: INTERFACE        (Next.js HUD, 3D R3F Engine, Tauri Shell, Win32 F9 Hook)
LAYER 5: INTEGRATIONS     (Universal Connector Gateway Waves 1–5, OAuth, Live Feeds)
LAYER 4: AGENTS & COMMANDS(25 Principal Agents, Subagents, 5,550 Commands, MCU Macros)
LAYER 3: ORCHESTRATOR     (Model Router, Personality, Talk-First, Task Machine)
LAYER 2: SECURITY & BUS   (RBAC, 9-Category Approvals, Prompt Guard, Redis Streams)
LAYER 1: STORAGE & CRYPTO (Postgres 28 Tables, Qdrant 1536d, SQLite, AES-256-GCM Vault)
LAYER 0: CONTRACTS        (Pure Pydantic + TypeScript Schemas, Enums, Feature Flags)
```

## Current Status: Phases 0–8.2 Complete

- **Layer 0 Python Contracts (canonical):** `packages/contracts/` (`jarvis_contracts`; legacy `backend/contracts/` retained as read-only shim)
- **Layer 0 TypeScript Mirror:** `packages/contracts-ts/`
- **Priority-1 Voice Macros (30):** `backend/commands/voice_macros.yaml`
- **Oration Style Profile (hot-swappable):** `config/oration_profile.yaml`
- **Infrastructure:** `infra/docker-compose.yml`, `infra/setup_windows.ps1`, `.env.example`
- **Docs Suite:** `docs/` (`ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`, `SECURITY_MODEL.md`, `FEATURE_LEDGER.md`, `DATABASE_SCHEMA.md`, `AGENT_REGISTRY.md`, `RECOVERY.md`)
- **Automated Verification:** `tests/phase0/`–`tests/phase8/`, `tests/reboot/`

## Running Phase 0 Verification

```bash
python3 -m unittest discover -s tests/phase0 -v
```

## Locked Feature Flags (v5.3)

| Flag | Default | Notes |
| --- | --- | --- |
| `COMPANION_TALK_FIRST` | `true` | Proactive verbal companion mode |
| `TONE_WELLBEING_PULSE` | `true` | Opt-in local tone/fatigue gauge (non-medical) |
| `MUSIC_CONTROLS` | `false` | Stripped per v5.2 |
| `LAPTOP_NAVIGATION_MODE` | `false` | ON HOLD — contract & `"Use my laptop"` reserved |
| `CLOUD_SANDBOX` | `false` | Optional isolated cloud computer (Phase 13) |
