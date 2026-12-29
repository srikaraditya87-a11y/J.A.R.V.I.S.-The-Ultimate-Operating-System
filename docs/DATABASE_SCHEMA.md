# PROJECT J.A.R.V.I.S. — Core Database Entities (Phase 1 Target)

PostgreSQL 16 (`pgvector`) hosts 28 normalised, Alembic-managed tables split into 6 domains. Plaintext API credentials are never stored in application tables.

1. **Identity & Sessions (5):** `users`, `devices`, `sessions`, `conversations`, `messages`
2. **Agents & Execution (6):** `agents`, `subagents`, `agent_registrations`, `tasks`, `subtasks`, `recovery_checkpoints`
3. **Commands & Routing (3):** `commands`, `command_executions`, `model_executions`
4. **Memory, Vision & Personal Trackers (6):** `memory_records`, `knowledge_documents`, `embeddings_meta`, `camera_analysis_records`, `expense_entries`, `idea_bank_entries`
5. **Security & Integrations (4):** `integrations`, `credential_refs`, `permissions`, `approvals`
6. **Command Deck, Voice, Telemetry & Audit (6):** `layouts`, `visual_objects`, `notifications`, `voice_sessions`, `system_telemetry`, `audit_events` *(append-only)*
