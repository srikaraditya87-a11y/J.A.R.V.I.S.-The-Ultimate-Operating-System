# PROJECT J.A.R.V.I.S. — Backup, Recovery & Cold-Reboot Guide (v5.4)

## 1. The rB-1.00–1.99 Verification Programme
Every infrastructure or schema change must pass all 10 automated checks in `backend/security/reboot.py` and `tests/reboot/test_rb_100_199_cold_reboot.py`:
- `rB-1.01` — Strict 7-layer dependency order (`contracts -> storage_crypto -> security_bus -> orchestrator -> agents -> integrations -> interface`).
- `rB-1.02` — Zero circular import cycles across all Python modules.
- `rB-1.03` — All 30 core tables + `system_settings` migrated idempotently.
- `rB-1.04` — Encrypted `CredentialVault` recovery using `JARVIS_MASTER_KEY`.
- `rB-1.05` — Task persistence and non-idempotent side-effect replay protection.
- `rB-1.06` — Pending approval requests persist cleanly across restarts.
- `rB-1.07` — Sensitive memories remain redacted (`[ENCRYPTED_IN_VAULT]`) in core DB and decrypt via Vault.
- `rB-1.08` — System settings and Emergency Lockdown state persist across restarts.
- `rB-1.09` — Append-only `audit_events` survive restarts with DB-level immutability triggers.
- `rB-1.10` — Principal Agent and Subagent registrations recover cleanly from storage.

## 2. Preventing Duplicate Side Effects on Crash
Before executing any non-idempotent action (email send, file delete, external API write), `IdempotentTaskRecovery` checks `recovery_checkpoints.side_effect_committed` for that step's `idempotency_key`. If already committed before the crash, the side effect is skipped and the task transitions directly to `COMPLETED` with an audit entry.

## 3. Running Cold-Reboot Verification Locally
Run from the repository root in PowerShell 7:
```powershell
pwsh infra/run_cold_reboot_check.ps1
```
