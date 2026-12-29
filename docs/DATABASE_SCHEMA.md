# Database Schema Blueprint (28 Normalized Entities — Layer 1)

| Group | Count | Tables |
| --- | --- | --- |
| Identity & Sessions | 5 | `users`, `devices`, `sessions`, `conversations`, `messages` |
| Agents & Execution | 6 | `agents`, `subagents`, `agent_registrations`, `tasks`, `subtasks`, `recovery_checkpoints` |
| Commands & Routing | 3 | `commands`, `command_executions`, `model_executions` |
| Memory, Vision & Trackers | 6 | `memory_records`, `knowledge_documents`, `embeddings_meta`, `camera_analysis_records`, `expense_entries`, `idea_bank_entries` |
| Security & Integrations | 4 | `integrations`, `credential_refs`, `permissions`, `approvals` |
| Command Deck, Voice & Telemetry | 4+ | `layouts`, `visual_objects`, `notifications`, `voice_sessions`, `system_telemetry`, `audit_events` *(append-only)* |

## Vector Storage

- **Engine:** Qdrant
- **Collection:** `jarvis_memory_1536`
- **Dimension:** `1536`
- **Degradation:** Optional at boot; reports `DEGRADED` on Diagnostics HUD if unreachable.
