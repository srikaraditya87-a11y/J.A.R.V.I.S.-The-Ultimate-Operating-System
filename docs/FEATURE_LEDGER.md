# PROJECT J.A.R.V.I.S. — Implementation & Verification Ledger

| Feature ID | Name | Owner | Dependencies | Status | Evidence / Tests | Limitations |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `F-000` | Monorepo & Local Docker Stack | Infra | Docker/WSL2 | Configured (Phase 0) | `infra/docker-compose.yml` | Requires local Docker Desktop |
| `F-001` | Layer 0 Contracts (Python + TS) | Contracts | Pydantic v2, TS | **Operational** (`1dd6343`) | 54 symbols; `test_drop02_contracts.py` (7/7 pass) | `tsc` pending network/local TypeScript |
| `F-002` | Precision 6-Continent Clocks & Universal Live Configs | Integrations | NTP, Open-Meteo, APIs | **Configured** (Drop 0.3) | `test_drop03_configs.py` | Optional keys needed for NSE/Football/Cricket |
| `F-003` | MCU Non-Suit Macro Pack (30 Macros) | Commands | Agents 01–24 | **Defined** (Drop 0.3) | `test_drop03_configs.py` | Handlers wired in Phases 3–11 |
| `F-004` | 7-Layer Kernel & rB-1.00–1.99 Reboot Suite | Kernel | Storage, Redis | Planned (Phase 1) | Pending | — |
| `F-005` | 25 Principal Agents + Task Machine | Agents | Orchestrator | Planned (Phase 3) | Pending | — |
| `F-006` | Multi-Wake-Word Voice + Global F9 | Voice/Desktop | openWakeWord, Tauri | Planned (Phase 4–5) | Pending | — |
| `F-007` | 3D Command Deck & 17 Workspaces | Interface | Next.js, R3F | Planned (Phase 6–7) | Pending | Screen 3D (not physical optics) |
| `F-008` | 5,550-Command Ecosystem | Commands | Agents, Security | Planned (Phase 11) | Pending | — |
| `F-009` | Music Controls | Media | — | **Disabled** (v5.2) | N/A | Removed per user preference |
| `F-010` | Laptop Navigation Mode (`"Use my laptop"`) | Computer | Win32 Companion | **ON HOLD** (v5.2) | Contract verified (`1dd6343`) | Implementation held until requested |
