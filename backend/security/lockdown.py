from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import hmac
import secrets

from jarvis_contracts import AgentDomain, AuditEvent, SecurityLockdownState

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import AuditRepository, CredentialVault, SettingsRepository

LOCKDOWN_STATE_KEY = "security.lockdown_state"
LOCKDOWN_PASSPHRASE_VAULT_KEY = "vlt_owner_lockdown_passphrase_hash"


class LockdownController:
    """Manages emergency system isolation with passphrase-verified release."""

    def __init__(
        self,
        settings: SettingsRepository,
        vault: CredentialVault,
        audit: AuditRepository,
        bus: EventBus,
    ) -> None:
        self._settings = settings
        self._vault = vault
        self._audit = audit
        self._bus = bus
        self._state = SecurityLockdownState()

    @property
    def state(self) -> SecurityLockdownState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._state.active

    async def load_persisted_state(self) -> SecurityLockdownState:
        raw = await self._settings.get_setting(LOCKDOWN_STATE_KEY)
        if raw is not None:
            self._state = SecurityLockdownState.model_validate(raw)
        else:
            self._state = SecurityLockdownState()
        return self._state

    @staticmethod
    def _hash_passphrase(passphrase: str, salt_hex: str) -> str:
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            passphrase.encode("utf-8"),
            bytes.fromhex(salt_hex),
            150_000,
            dklen=32,
        )
        return f"{salt_hex}:{derived.hex()}"

    async def configure_owner_passphrase(self, passphrase: str) -> None:
        if len(passphrase.strip()) < 8:
            raise ValueError("Owner lockdown passphrase must be at least 8 characters.")
        salt_hex = secrets.token_hex(16)
        encoded = self._hash_passphrase(passphrase, salt_hex)
        await self._vault.store_secret(
            label="owner_lockdown_passphrase",
            secret_value=encoded,
            vault_key_id=LOCKDOWN_PASSPHRASE_VAULT_KEY,
        )
        await self._audit.append(
            AuditEvent(
                actor="local_owner",
                agent_id=AgentDomain.SECURITY_PRIVACY,
                action="security.lockdown_passphrase_configured",
                resource="lockdown_controller",
                outcome="executed",
            )
        )

    async def _verify_passphrase(self, passphrase: str) -> bool:
        try:
            stored = await self._vault.retrieve_secret(LOCKDOWN_PASSPHRASE_VAULT_KEY)
        except KeyError:
            return False
        if ":" not in stored:
            return False
        salt_hex, expected_hash = stored.split(":", 1)
        candidate = self._hash_passphrase(passphrase, salt_hex).split(":", 1)[1]
        return hmac.compare_digest(expected_hash, candidate)

    async def activate(
        self,
        *,
        actor: str,
        reason: str = "Manual emergency lockdown ('Protect the Core').",
    ) -> SecurityLockdownState:
        self._state = SecurityLockdownState(
            active=True,
            reason=reason,
            outbound_integrations_frozen=True,
            elevated_approvals_blocked=True,
            activated_at=datetime.now(UTC),
        )
        await self._settings.set_setting(
            LOCKDOWN_STATE_KEY, self._state.model_dump(mode="json")
        )
        await self._audit.append(
            AuditEvent(
                actor=actor,
                agent_id=AgentDomain.SECURITY_PRIVACY,
                action="security.lockdown_activated",
                resource="system",
                outcome="executed",
                details={"reason": reason},
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.SECURITY_AUDIT,
                    event_type="security.lockdown_activated",
                    producer="security.lockdown",
                    payload={"actor": actor, "reason": reason},
                )
            )
        return self._state

    async def lift(
        self,
        *,
        actor: str,
        owner_passphrase: str | None,
        confirmation_acknowledged: bool = False,
    ) -> SecurityLockdownState:
        """Lifts lockdown ONLY when local_owner provides explicit confirmation + valid passphrase."""
        if not self._state.active:
            return self._state

        if actor != "local_owner" or not confirmation_acknowledged or not owner_passphrase:
            await self._audit.append(
                AuditEvent(
                    actor=actor,
                    agent_id=AgentDomain.SECURITY_PRIVACY,
                    action="security.lockdown_lift_attempt",
                    resource="system",
                    outcome="denied",
                    details={"reason": "Missing local_owner confirmation or passphrase."},
                )
            )
            raise PermissionError(
                "Lifting emergency lockdown requires local_owner confirmation and a valid owner passphrase."
            )

        valid = await self._verify_passphrase(owner_passphrase)
        if not valid:
            await self._audit.append(
                AuditEvent(
                    actor=actor,
                    agent_id=AgentDomain.SECURITY_PRIVACY,
                    action="security.lockdown_lift_attempt",
                    resource="system",
                    outcome="denied",
                    details={"reason": "Invalid owner passphrase."},
                )
            )
            raise PermissionError("Invalid owner passphrase; emergency lockdown remains active.")

        self._state = SecurityLockdownState(
            active=False,
            reason=None,
            outbound_integrations_frozen=False,
            elevated_approvals_blocked=False,
            activated_at=None,
        )
        await self._settings.set_setting(
            LOCKDOWN_STATE_KEY, self._state.model_dump(mode="json")
        )
        await self._audit.append(
            AuditEvent(
                actor=actor,
                agent_id=AgentDomain.SECURITY_PRIVACY,
                action="security.lockdown_lifted",
                resource="system",
                outcome="executed",
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.SECURITY_AUDIT,
                    event_type="security.lockdown_lifted",
                    producer="security.lockdown",
                    payload={"actor": actor},
                )
            )
        return self._state
