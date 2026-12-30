from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from typing import Any
from uuid import uuid4

from jarvis_contracts import AgentDescriptor, AgentDomain, ModelRoutingProfile, SubagentDescriptor

from .database import DatabaseManager


@dataclass(frozen=True)
class AgentRegistrationRecord:
    registration_id: str
    agent_id: AgentDomain
    version: str
    status: str
    manifest: dict[str, Any]
    registered_at: str


class AgentRegistryRepository:
    """Layer 1 persistence for Principal Agents, Subagents, and versioned registrations."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def save_agent(
        self,
        descriptor: AgentDescriptor,
        *,
        version: str = "5.4.0",
        status: str = "active",
    ) -> AgentRegistrationRecord:
        now = datetime.now(UTC).isoformat()
        await self._db.execute(
            """
            INSERT INTO agents (
                agent_id, display_name, role, default_routing,
                allowed_tools_json, memory_scopes_json, enabled, is_dynamic, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                display_name = excluded.display_name,
                role = excluded.role,
                default_routing = excluded.default_routing,
                allowed_tools_json = excluded.allowed_tools_json,
                memory_scopes_json = excluded.memory_scopes_json,
                enabled = excluded.enabled,
                is_dynamic = excluded.is_dynamic,
                updated_at = excluded.updated_at;
            """,
            (
                descriptor.agent_id.value,
                descriptor.display_name,
                descriptor.role,
                descriptor.default_routing.value,
                json.dumps(list(descriptor.allowed_tools)),
                json.dumps(list(descriptor.memory_scopes)),
                int(descriptor.enabled),
                int(descriptor.is_dynamic),
                now,
            ),
        )

        await self._db.execute(
            "DELETE FROM subagents WHERE parent_agent_id = ?;",
            (descriptor.agent_id.value,),
        )
        for sub in descriptor.subagents:
            await self._db.execute(
                """
                INSERT INTO subagents (
                    subagent_id, parent_agent_id, name, role, allowed_tools_json
                ) VALUES (?, ?, ?, ?, ?);
                """,
                (
                    sub.subagent_id,
                    descriptor.agent_id.value,
                    sub.name,
                    sub.role,
                    json.dumps(list(sub.allowed_tools)),
                ),
            )

        reg = AgentRegistrationRecord(
            registration_id=f"reg_{uuid4().hex}",
            agent_id=descriptor.agent_id,
            version=version,
            status=status,
            manifest=descriptor.model_dump(mode="json"),
            registered_at=now,
        )
        await self._db.execute(
            """
            INSERT INTO agent_registrations (
                registration_id, agent_id, version, status, manifest_json, registered_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                reg.registration_id,
                reg.agent_id.value,
                reg.version,
                reg.status,
                json.dumps(reg.manifest),
                reg.registered_at,
            ),
        )
        return reg

    async def get_agent(self, agent_id: AgentDomain) -> AgentDescriptor | None:
        row = await self._db.fetchone(
            "SELECT * FROM agents WHERE agent_id = ?;", (agent_id.value,)
        )
        if row is None:
            return None
        return await self._hydrate_agent(row)

    async def list_agents(self) -> list[AgentDescriptor]:
        rows = await self._db.fetchall("SELECT * FROM agents ORDER BY agent_id ASC;")
        return [await self._hydrate_agent(r) for r in rows]

    async def list_registrations(
        self, agent_id: AgentDomain | None = None
    ) -> list[AgentRegistrationRecord]:
        if agent_id is not None:
            rows = await self._db.fetchall(
                "SELECT * FROM agent_registrations WHERE agent_id = ? ORDER BY registered_at DESC;",
                (agent_id.value,),
            )
        else:
            rows = await self._db.fetchall(
                "SELECT * FROM agent_registrations ORDER BY registered_at DESC;"
            )
        return [
            AgentRegistrationRecord(
                registration_id=str(r["registration_id"]),
                agent_id=AgentDomain(str(r["agent_id"])),
                version=str(r["version"]),
                status=str(r["status"]),
                manifest=json.loads(str(r["manifest_json"])),
                registered_at=str(r["registered_at"]),
            )
            for r in rows
        ]

    async def _hydrate_agent(self, row: dict[str, Any]) -> AgentDescriptor:
        domain = AgentDomain(str(row["agent_id"]))
        sub_rows = await self._db.fetchall(
            "SELECT * FROM subagents WHERE parent_agent_id = ? ORDER BY subagent_id ASC;",
            (domain.value,),
        )
        subagents = tuple(
            SubagentDescriptor(
                subagent_id=str(sr["subagent_id"]),
                name=str(sr["name"]),
                parent_domain=domain,
                role=str(sr["role"]),
                allowed_tools=tuple(json.loads(str(sr["allowed_tools_json"]))),
            )
            for sr in sub_rows
        )
        return AgentDescriptor(
            agent_id=domain,
            display_name=str(row["display_name"]),
            role=str(row["role"]),
            default_routing=ModelRoutingProfile(str(row["default_routing"])),
            subagents=subagents,
            allowed_tools=tuple(json.loads(str(row["allowed_tools_json"]))),
            memory_scopes=tuple(json.loads(str(row["memory_scopes_json"]))),
            enabled=bool(row["enabled"]),
            is_dynamic=bool(row["is_dynamic"]),
        )
