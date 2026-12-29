# Architecture — Project J.A.R.V.I.S. (v5.3)

## 7-Layer Kernel Rule

Every module belongs to **exactly one** layer and may only import from layers strictly below it (`0 .. N-1`):

| Layer | Name | Directory | Allowed Dependencies |
| --- | --- | --- | --- |
| 0 | Contracts | `backend/contracts/`, `packages/contracts-ts/` | stdlib, `pydantic`, Layer 0 |
| 1 | Storage & Crypto | `backend/storage/`, `backend/kernel/` | Layer 0 |
| 2 | Security & Bus | `backend/security/`, `backend/bus/` | Layers 0–1 |
| 3 | Orchestrator | `backend/orchestrator/` | Layers 0–2 |
| 4 | Agents & Commands | `backend/agents/`, `backend/commands/` | Layers 0–3 |
| 5 | Integrations | `backend/integrations/` | Layers 0–4 |
| 6 | Interface | `apps/hud/`, `apps/desktop/` | Layer 0 TS mirror + IPC/API |

## Hard Kernel Rules

1. **Strict Downward Imports:** Enforced by `backend/kernel/validator.py` (Phase 1).
2. **No Cross-Service DB Sneaking:** Layers 3–5 call typed interfaces exposed by Layer 1 (`storage`).
3. **Fail-Safe Boot:** Core services (Postgres, Redis, Crypto Vault) halt boot if unreachable. Optional services (Qdrant, ElevenLabs, Cloud Sandbox, OAuth connectors) degrade gracefully and report `DEGRADED`.
4. **Idempotent Cold Reboot (`rB-1.00–1.99`):** Non-idempotent actions require an `idempotency_key` and persisted `ApprovalRecord` before execution.

## Redis Streams Event Bus (Layer 2)

- `jarvis:voice.events` — Wake-word hits, barge-in, instant F9 audio kill
- `jarvis:task.lifecycle` — Transitions across all 9 task states
- `jarvis:live.feeds` — Universal live ticks (sports, markets, news, weather)
- `jarvis:security.audit` — Approval prompts, blocked prompt injections, lockdowns
- `jarvis:telemetry.60hz` — Hardware & service metrics pushed to Command Deck HUD
