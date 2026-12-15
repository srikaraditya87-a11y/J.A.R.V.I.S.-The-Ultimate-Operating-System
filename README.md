# J.A.R.V.I.S. — The Ultimate Operating System (v3.0)

An autonomous, multi-agent, voice-first personal AI operating system built around a strict **headless multi-agent OS kernel (Phases 0–13)** targeting **500,000+ authentic lines of code**, with **Phase 14** reserved for the user-owned hologram renderer, 3D globe, tab controls, and 17 full-screen visual HUD workspaces.

---

## Core Architecture

- **Headless OS Kernel (Phases 1–13):** Exposes strongly typed REST APIs and real-time WebSockets (`ws/hud-stream` and `ws/spatial-ingest`).
- **107-Agent Fleet:** **15 primary agents** with at least **5 registered sub-agents each**, coordinated by **Central Orchestrator (Agent 01)** and a single **Global Speech Director**.
- **Cognitive & Custom Command Engine (Phase 5):** Replaces static phrasing tables with a **Dynamic Cognitive Reasoning Engine** (4-tier persistent memory + compressed session context + dynamic MCP tool discovery), a **User-Generated Custom Command Engine** (auto-paraphrase expansion + 3-tier fuzzy/semantic/reasoning router), and an **App-Specific Behaviour Settings API**.
- **On-Device Spatial Control:** Local-only MediaPipe/ONNX 21-point hand and head tracking emitting normalized gestures (`EXPLODE_LAYERS`, `COLLAPSE_MERGE`, `BOOK_SPREAD`, `ORBIT_LOCK_ZOOM`, `AIR_VIEWFINDER`, `PUSH_TO_CLOUD`, `FIST_CRUMPLE_DISMISS`, `PINCH_THROW`, `ROTARY_DIAL`, `QUICK_SNAP_HUSH`, `PEACE_SPLIT`, `LASSO_GROUP`) and multimodal point-and-speak fusion. Raw webcam frames never leave local RAM.
- **Persona (`prompts/jarvis_persona_v3.md`):** Calm, technically crisp British digital butler with telemetry-anchored dry wit, stakes-adaptive wit dial (`0.85` down to `0.05` at safety gates), zero emojis, zero filler, and a dual `speech` / `screen` output contract.
- **The 7 Immutable Laws (`docs/architecture/LAWS.md`):** Zero-Mock, Single-Authority Speech, Supreme Interrupt (`<100 ms`), Central Permission Authority, Untrusted Data Quarantine, Strict Local vs. Cloud Boundary, and On-Device Camera Privacy.

---

## Monorepo Layout

```text
J.A.R.V.I.S.-The-Ultimate-Operating-System/
├── GEMINI.md / AGENTS.md                # Identical canonical engineering lawbooks
├── docs/
│   ├── architecture/LAWS.md             # The 7 Immutable Laws
│   └── feature_register.md              # Section 30 Honest Feature-Completion Register
├── prompts/jarvis_persona_v3.md         # Master persona & dual speech/screen contract
├── packages/
│   ├── contracts/python/jarvis_contracts/
│   └── connectors/
├── services/
│   ├── orchestrator/                    # app/ & db/migrations/
│   ├── voice-engine/
│   ├── agents/
│   └── proactive/
├── apps/
│   ├── desktop-win/                     # Native Windows host (Tauri v2 at Phase 6.00)
│   └── hud-web/                         # Phase 14 visual HUD host
├── infra/
│   ├── docker/
│   └── cloud-computer/
├── scripts/
│   ├── verify_bedrock.sh                # Linux / WSL environment doctor
│   └── verify_bedrock.ps1               # Windows native hardware & toolchain doctor
└── tests/
```

---

## Decimal Roadmap (`0.00–14.99`)

Every phase executes in deterministic decimal increments (`X.00–X.09` Contracts, `X.10–X.69` Implementation, `X.70–X.79` Tests, `X.80–X.89` Local Repair, `X.90–X.99` Local Gloss):

- **Phase 0 (`0.00–0.99`) — Bedrock (`v0.99-bedrock`):** Monorepo topology, lawbooks, persona, CI secret-scan & honest LOC meter, polyglot workspaces, and dual-OS doctors.
- **Phases 1–4 (`1.00–4.99`):** Core contracts/DB/auth, Central Orchestrator & Permission Authority, Global Speech Director & `<100 ms` Supreme Interrupt, REST + `ws/hud-stream` / `ws/spatial-ingest`.
- **Phases 5–7 (`5.00–7.99`):** Dynamic Cognitive & Custom Command Engine, Windows native desktop host + on-device spatial tracking, isolated `cloud_sandbox` execution.
- **Phases 8–11 (`8.00–11.99`):** Full 107-agent fleet (15 primary + sub-agents), proactive observers, external connectors.
- **Phase 12 (`12.00–12.99`):** Full System-Wide Repair.
- **Phase 13 (`13.00–13.99`):** Full System-Wide Gloss & headless kernel completion.
- **Phase 14 (`14.00–14.99`):** User-owned visual HUD (holograms, 3D globe, tab controls, 17 full-screen workspaces).

---

## Quick Start

1. **Copy environment template (never commit `.env`):**
   ```bash
   cp .env.example .env
   ```
2. **Run the Bedrock Environment Doctor:**
   - **WSL / Linux:**
     ```bash
     chmod +x scripts/verify_bedrock.sh
     ./scripts/verify_bedrock.sh
     ```
   - **Windows PowerShell:**
     ```powershell
     .\scripts\verify_bedrock.ps1
     ```
3. **Install pre-commit hooks (optional local secret & lint guard):**
   ```bash
   pre-commit install
   ```
