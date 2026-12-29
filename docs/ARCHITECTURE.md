# PROJECT J.A.R.V.I.S. — Architecture Specification (v5.4)

## 1. Local-First Principle & Original Visual Identity
The user's Windows PC is the authoritative control plane hosting PostgreSQL (`pgvector`), Redis, Qdrant, FastAPI, the 25-agent runtime, the Voice Runtime, and the Next.js/Tauri Command Deck. No permanent cloud backend is required.

All 3D visualisations use a 100% original pure-black, minimalist geometric & scientific aesthetic (3D Earth globe, neural network topology, waveforms, CAD/molecular assemblies, data sheets, and floating HUD panels). No third-party film franchises, characters, armour/suits, or branded holographic assets are permitted anywhere in the repository.

## 2. Strict 7-Layer Dependency Graph
Modules may only import downward (`Layer N -> Layer 0..N-1`). Circular imports are rejected by `backend/kernel/validator.py` during boot and CI.

0. `packages/contracts` (`jarvis_contracts` & `@jarvis/contracts`) — Pure schemas, enums, feature flags (54 symbols).
1. `backend/storage` — PostgreSQL (28 tables + Alembic), SQLite cache, Qdrant (1536-dim), AES-256-GCM Credential Vault.
2. `backend/security` & `backend/bus` — RBAC, 9-category approvals, prompt-injection guard, append-only audit log, Redis Streams event bus.
3. `backend/orchestrator` — Dynamic Model Router (FAST/BALANCED/ADVANCED), 6-layer Context Manager, Personality Engine, Companion (Talk-First) Mode, Tone Pulse.
4. `backend/agents` & `backend/commands` — 25 Principal Agents, subagents, 9-state persistent Task Machine, 5,550+ Command Registry, 30 Priority-1 Voice Macros.
5. `backend/integrations`, `backend/voice`, `backend/vision`, `backend/computer` — Universal Connector Gateway (Waves 1–5), multi-wake-word audio, camera OCR/vision cards, Playwright & Windows IPC.
6. `frontend/` & `desktop/` — Next.js + Three.js/R3F Command Deck (17 workspaces, 6 environments) + Tauri native Windows Companion (Global F9 hook).

## 3. Active Feature Flags (v5.4)
- `FEATURE_COMPANION_TALK_FIRST=true` — Proactive narration with instant barge-in / F9 cutoff.
- `FEATURE_TONE_WELLBEING_PULSE=true` — Opt-in local conversational tone & fatigue indicator (strictly non-medical).
- `FEATURE_MUSIC_CONTROLS=false` — Disabled per v5.2.
- `FEATURE_LAPTOP_NAVIGATION_MODE=false` — Reserved (`"Use my laptop"`), currently **ON HOLD**.
- `FEATURE_CLOUD_SANDBOX=false` — Optional ephemeral execution gateway (Phase 13).
