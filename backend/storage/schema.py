from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    name: str
    domain: str
    ddl: str


CORE_TABLES: tuple[TableSpec, ...] = (
    # --- 1. Identity & Sessions (5) ---
    TableSpec(
        name="users",
        domain="identity",
        ddl="""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'owner',
            preferences_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="devices",
        domain="identity",
        ddl="""
        CREATE TABLE IF NOT EXISTS devices (
            device_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            device_name TEXT NOT NULL,
            platform TEXT NOT NULL,
            trusted INTEGER NOT NULL DEFAULT 1,
            last_seen_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="sessions",
        domain="identity",
        ddl="""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            device_id TEXT REFERENCES devices(device_id) ON DELETE SET NULL,
            token_hash TEXT NOT NULL UNIQUE,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="conversations",
        domain="identity",
        ddl="""
        CREATE TABLE IF NOT EXISTS conversations (
            conversation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            project_id TEXT,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="messages",
        domain="identity",
        ddl="""
        CREATE TABLE IF NOT EXISTS messages (
            message_id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        """,
    ),
    # --- 2. Agents & Execution (6) ---
    TableSpec(
        name="agents",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL,
            default_routing TEXT NOT NULL,
            allowed_tools_json TEXT NOT NULL DEFAULT '[]',
            memory_scopes_json TEXT NOT NULL DEFAULT '[]',
            enabled INTEGER NOT NULL DEFAULT 1,
            is_dynamic INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="subagents",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS subagents (
            subagent_id TEXT PRIMARY KEY,
            parent_agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            allowed_tools_json TEXT NOT NULL DEFAULT '[]'
        );
        """,
    ),
    TableSpec(
        name="agent_registrations",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS agent_registrations (
            registration_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
            version TEXT NOT NULL,
            status TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            registered_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="tasks",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            parent_task_id TEXT REFERENCES tasks(task_id) ON DELETE SET NULL,
            request_text TEXT NOT NULL,
            owner_agent TEXT NOT NULL,
            assigned_subagents_json TEXT NOT NULL DEFAULT '[]',
            state TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 5,
            progress_pct REAL NOT NULL DEFAULT 0.0,
            idempotency_key TEXT UNIQUE,
            is_overnight_job INTEGER NOT NULL DEFAULT 0,
            payload_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="subtasks",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS subtasks (
            subtask_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
            subagent_id TEXT NOT NULL,
            state TEXT NOT NULL,
            input_json TEXT NOT NULL DEFAULT '{}',
            output_json TEXT,
            started_at TEXT,
            completed_at TEXT
        );
        """,
    ),
    TableSpec(
        name="recovery_checkpoints",
        domain="agents",
        ddl="""
        CREATE TABLE IF NOT EXISTS recovery_checkpoints (
            checkpoint_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
            step_name TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            state_snapshot_json TEXT NOT NULL,
            side_effect_committed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """,
    ),
    # --- 3. Commands & Routing (3) ---
    TableSpec(
        name="commands",
        domain="commands",
        ddl="""
        CREATE TABLE IF NOT EXISTS commands (
            command_id TEXT PRIMARY KEY,
            domain TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            handler_ref TEXT NOT NULL,
            approval_category TEXT,
            is_priority_macro INTEGER NOT NULL DEFAULT 0,
            definition_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="command_executions",
        domain="commands",
        ddl="""
        CREATE TABLE IF NOT EXISTS command_executions (
            request_id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL,
            actor_user_id TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            succeeded INTEGER NOT NULL,
            requires_approval INTEGER NOT NULL DEFAULT 0,
            approval_id TEXT,
            output_json TEXT NOT NULL DEFAULT '{}',
            error TEXT,
            duration_ms REAL NOT NULL DEFAULT 0.0,
            completed_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="model_executions",
        domain="commands",
        ddl="""
        CREATE TABLE IF NOT EXISTS model_executions (
            execution_id TEXT PRIMARY KEY,
            task_id TEXT,
            agent_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            model_name TEXT NOT NULL,
            routing_profile TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            latency_ms REAL NOT NULL DEFAULT 0.0,
            succeeded INTEGER NOT NULL,
            error_detail TEXT,
            created_at TEXT NOT NULL
        );
        """,
    ),
    # --- 4. Memory, Vision & Personal Trackers (6) ---
    TableSpec(
        name="memory_records",
        domain="memory",
        ddl="""
        CREATE TABLE IF NOT EXISTS memory_records (
            memory_id TEXT PRIMARY KEY,
            layer TEXT NOT NULL,
            provenance TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            encrypted_ref_id TEXT,
            project_id TEXT,
            source_ref TEXT,
            tags_json TEXT NOT NULL DEFAULT '[]',
            user_approved INTEGER NOT NULL DEFAULT 0,
            is_sensitive INTEGER NOT NULL DEFAULT 0,
            version INTEGER NOT NULL DEFAULT 1,
            embedding_model TEXT,
            embedding_dim INTEGER NOT NULL DEFAULT 1536,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="knowledge_documents",
        domain="memory",
        ddl="""
        CREATE TABLE IF NOT EXISTS knowledge_documents (
            doc_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_uri TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            indexed_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="embeddings_meta",
        domain="memory",
        ddl="""
        CREATE TABLE IF NOT EXISTS embeddings_meta (
            vector_id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL,
            collection_name TEXT NOT NULL,
            model_name TEXT NOT NULL,
            dimension INTEGER NOT NULL DEFAULT 1536,
            created_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="camera_analysis_records",
        domain="vision",
        ddl="""
        CREATE TABLE IF NOT EXISTS camera_analysis_records (
            card_id TEXT PRIMARY KEY,
            subject TEXT NOT NULL,
            overall_confidence REAL NOT NULL,
            card_json TEXT NOT NULL,
            analysis_method TEXT NOT NULL,
            dismissed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="expense_entries",
        domain="trackers",
        ddl="""
        CREATE TABLE IF NOT EXISTS expense_entries (
            expense_id TEXT PRIMARY KEY,
            amount_str TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'INR',
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            payment_method TEXT,
            logged_via TEXT NOT NULL DEFAULT 'voice',
            occurred_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="idea_bank_entries",
        domain="trackers",
        ddl="""
        CREATE TABLE IF NOT EXISTS idea_bank_entries (
            idea_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            domain_tags_json TEXT NOT NULL DEFAULT '[]',
            related_project TEXT,
            priority INTEGER NOT NULL DEFAULT 3,
            archived INTEGER NOT NULL DEFAULT 0,
            captured_at TEXT NOT NULL
        );
        """,
    ),
    # --- 5. Security & Integrations (4) ---
    TableSpec(
        name="integrations",
        domain="integrations",
        ddl="""
        CREATE TABLE IF NOT EXISTS integrations (
            connector_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            status TEXT NOT NULL,
            capabilities_json TEXT NOT NULL DEFAULT '[]',
            config_json TEXT NOT NULL DEFAULT '{}',
            last_health_check_at TEXT,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="credential_refs",
        domain="security",
        ddl="""
        CREATE TABLE IF NOT EXISTS credential_refs (
            credential_ref_id TEXT PRIMARY KEY,
            connector_id TEXT,
            label TEXT NOT NULL,
            vault_key_id TEXT NOT NULL UNIQUE,
            cipher_suite TEXT NOT NULL,
            created_at TEXT NOT NULL,
            rotated_at TEXT
        );
        """,
    ),
    TableSpec(
        name="permissions",
        domain="security",
        ddl="""
        CREATE TABLE IF NOT EXISTS permissions (
            permission_id TEXT PRIMARY KEY,
            principal TEXT NOT NULL,
            capability TEXT NOT NULL,
            resource_pattern TEXT NOT NULL,
            effect TEXT NOT NULL DEFAULT 'allow',
            granted_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="approvals",
        domain="security",
        ddl="""
        CREATE TABLE IF NOT EXISTS approvals (
            approval_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            requesting_agent TEXT NOT NULL,
            command_id TEXT NOT NULL,
            summary TEXT NOT NULL,
            exact_action_preview_json TEXT NOT NULL,
            idempotency_key TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            decided_at TEXT,
            expires_at TEXT,
            decision_note TEXT
        );
        """,
    ),
    # --- 6. Command Deck, Voice, Telemetry & Audit (6) ---
    TableSpec(
        name="layouts",
        domain="deck",
        ddl="""
        CREATE TABLE IF NOT EXISTS layouts (
            layout_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            environment TEXT NOT NULL,
            active_workspace TEXT NOT NULL,
            manual_layout_locked INTEGER NOT NULL DEFAULT 0,
            snapshot_json TEXT NOT NULL,
            saved_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="visual_objects",
        domain="deck",
        ddl="""
        CREATE TABLE IF NOT EXISTS visual_objects (
            object_id TEXT PRIMARY KEY,
            layout_id TEXT NOT NULL REFERENCES layouts(layout_id) ON DELETE CASCADE,
            object_type TEXT NOT NULL,
            label TEXT NOT NULL,
            node_json TEXT NOT NULL,
            visible INTEGER NOT NULL DEFAULT 1
        );
        """,
    ),
    TableSpec(
        name="notifications",
        domain="deck",
        ddl="""
        CREATE TABLE IF NOT EXISTS notifications (
            notification_id TEXT PRIMARY KEY,
            priority TEXT NOT NULL,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="voice_sessions",
        domain="voice",
        ddl="""
        CREATE TABLE IF NOT EXISTS voice_sessions (
            session_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            primary_provider TEXT NOT NULL,
            state_json TEXT NOT NULL,
            started_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="system_telemetry",
        domain="telemetry",
        ddl="""
        CREATE TABLE IF NOT EXISTS system_telemetry (
            telemetry_id TEXT PRIMARY KEY,
            metric_group TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        );
        """,
    ),
    TableSpec(
        name="audit_events",
        domain="security",
        ddl="""
        CREATE TABLE IF NOT EXISTS audit_events (
            event_id TEXT PRIMARY KEY,
            actor TEXT NOT NULL,
            agent_id TEXT,
            action TEXT NOT NULL,
            resource TEXT NOT NULL,
            outcome TEXT NOT NULL,
            approval_id TEXT,
            details_json TEXT NOT NULL DEFAULT '{}',
            timestamp TEXT NOT NULL
        );
        """,
    ),
)

CORE_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_tasks_state_owner ON tasks(state, owner_agent);",
    "CREATE INDEX IF NOT EXISTS idx_tasks_overnight ON tasks(is_overnight_job, state);",
    "CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status, requested_at);",
    "CREATE INDEX IF NOT EXISTS idx_memory_layer_project ON memory_records(layer, project_id);",
    "CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_events(timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_expenses_occurred ON expense_entries(occurred_at);",
    "CREATE INDEX IF NOT EXISTS idx_ideas_archived ON idea_bank_entries(archived, priority);",
    "CREATE INDEX IF NOT EXISTS idx_settings_updated ON layouts(name, version);",
)

SETTINGS_KV_DDL = """
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

SQLITE_AUDIT_IMMUTABILITY_TRIGGERS: tuple[str, ...] = (
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
    BEFORE UPDATE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'audit_events is strictly append-only');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
    BEFORE DELETE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'audit_events is strictly append-only');
    END;
    """,
)

POSTGRES_AUDIT_IMMUTABILITY_SQL: tuple[str, ...] = (
    """
    CREATE OR REPLACE FUNCTION jarvis_block_audit_mutation()
    RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'audit_events is strictly append-only';
    END;
    $$ LANGUAGE plpgsql;
    """,
    """
    DROP TRIGGER IF EXISTS trg_audit_events_no_mutation ON audit_events;
    CREATE TRIGGER trg_audit_events_no_mutation
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION jarvis_block_audit_mutation();
    """,
)

TABLE_NAMES: tuple[str, ...] = tuple(spec.name for spec in CORE_TABLES)
