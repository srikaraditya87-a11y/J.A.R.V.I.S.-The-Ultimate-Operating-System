# Security Model — Project J.A.R.V.I.S. (v5.3)

## Core Guarantees

1. **No Secrets in Git:** `.env`, keys, certificates, vault files, and local databases are excluded by `.gitignore`. `.env.example` contains placeholders only.
2. **AES-256-GCM Credential Vault (Layer 1):** External tokens and OAuth secrets are encrypted at rest. `credential_refs` stores encrypted pointers only.
3. **9-Category Approval Gate (Layer 2):** Every non-idempotent or sensitive action requires an `idempotency_key` and a persisted `ApprovalRecord`:
   - `FILE_DESTRUCTIVE`
   - `EXTERNAL_COMMS_SEND`
   - `FINANCIAL_ACTION`
   - `OS_SYSTEM_CHANGE`
   - `BROWSER_FORM_SUBMIT`
   - `CREDENTIAL_ACCESS`
   - `NETWORK_EXTERNAL_WRITE`
   - `CAMERA_CAPTURE`
   - `CLOUD_SANDBOX_TRANSFER`
4. **Prompt-Injection Sanitizer (Layer 2):** Untrusted web, email, and document text passes through `PromptGuardVerdict` before reaching tools or agents.
5. **Append-Only Audit Log:** `audit_events` is append-only and never mutated or truncated by agents.
6. **Camera & Audio Privacy:** Explicit opt-in hardware activation, visible privacy indicators, immediate hardware release on disable, and zero hidden capture.
7. **Non-Medical Tone Pulse:** `TonePulseSnapshot` is strictly an informational pacing signal with an explicit non-medical disclaimer.
