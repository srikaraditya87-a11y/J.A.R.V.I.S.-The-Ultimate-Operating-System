"""Layer 1: Storage, Schema Migrations, Encrypted Credential Vault, and 1536d Vector Store.

Dependency rule: May ONLY import stdlib, third-party storage drivers,
jarvis_contracts (Layer 0), backend.kernel (Layer 0), and backend.storage.*
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_contracts import KernelLayer

from backend.kernel import JarvisKernel, ServiceDescriptor

from .agent_repo import AgentRegistrationRecord, AgentRegistryRepository
from .conversation_repo import (
    ContextQueryRepository,
    ConversationRecord,
    ConversationRepository,
    MessageRecord,
)
from .crypto import CredentialVault, VaultRecordMeta, VaultSecurityError
from .database import DatabaseManager
from .migrations import SchemaMigrationManager
from .model_repo import ModelExecutionEntry, ModelExecutionRepository
from .repositories import (
    ApprovalRepository,
    AuditRepository,
    MemoryRepository,
    SettingsRepository,
    TaskRepository,
)
from .schema import CORE_TABLES, TABLE_NAMES
from .vector_store import EMBEDDING_DIMENSION, LocalVectorStore, VectorHit, VectorPoint


@dataclass
class StorageContainer:
    db: DatabaseManager
    vault: CredentialVault
    vectors: LocalVectorStore
    tasks: TaskRepository
    approvals: ApprovalRepository
    memories: MemoryRepository
    audit: AuditRepository
    settings: SettingsRepository
    agents: AgentRegistryRepository
    model_executions: ModelExecutionRepository
    conversations: ConversationRepository
    context_queries: ContextQueryRepository


def register_storage_services(
    kernel: JarvisKernel,
    db: DatabaseManager,
    vault: CredentialVault,
    vectors: LocalVectorStore,
) -> StorageContainer:
    """Wires Layer 1 storage services into JarvisKernel with proper failure isolation."""
    kernel.register_service(
        ServiceDescriptor(
            name="storage_database",
            layer=KernelLayer.STORAGE_CRYPTO,
            required=True,
            description="Core 30-table relational store with schema migrations.",
            startup=db.connect,
            shutdown=db.close,
            health_check=db.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="storage_crypto_vault",
            layer=KernelLayer.STORAGE_CRYPTO,
            required=True,
            description="Isolated encrypted credential & sensitive memory vault.",
            startup=vault.open,
            shutdown=vault.close,
            health_check=vault.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="storage_vector_store",
            layer=KernelLayer.STORAGE_CRYPTO,
            required=False,
            description="1536-dimensional semantic vector store (optional graceful degradation).",
            startup=vectors.open,
            shutdown=vectors.close,
            health_check=vectors.health_check,
        )
    )

    return StorageContainer(
        db=db,
        vault=vault,
        vectors=vectors,
        tasks=TaskRepository(db),
        approvals=ApprovalRepository(db),
        memories=MemoryRepository(db, vault),
        audit=AuditRepository(db),
        settings=SettingsRepository(db),
        agents=AgentRegistryRepository(db),
        model_executions=ModelExecutionRepository(db),
        conversations=ConversationRepository(db),
        context_queries=ContextQueryRepository(db, vault),
    )


__all__ = [
    "AgentRegistrationRecord",
    "AgentRegistryRepository",
    "ApprovalRepository",
    "AuditRepository",
    "CORE_TABLES",
    "ContextQueryRepository",
    "ConversationRecord",
    "ConversationRepository",
    "CredentialVault",
    "DatabaseManager",
    "EMBEDDING_DIMENSION",
    "LocalVectorStore",
    "MemoryRepository",
    "MessageRecord",
    "ModelExecutionEntry",
    "ModelExecutionRepository",
    "SchemaMigrationManager",
    "SettingsRepository",
    "StorageContainer",
    "TABLE_NAMES",
    "TaskRepository",
    "VaultRecordMeta",
    "VaultSecurityError",
    "VectorHit",
    "VectorPoint",
    "register_storage_services",
]
