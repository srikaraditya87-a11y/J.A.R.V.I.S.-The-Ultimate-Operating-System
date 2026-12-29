# PROJECT J.A.R.V.I.S. — Security Model (v5.3)

## 1. Enforcement Architecture
- **Centralised Policy Gate:** Every tool invocation and command passes through `backend/security` before execution. Natural-language intent matching can never bypass permission checks.
- **Zero Plaintext Credentials:** API keys and OAuth tokens live inside an AES-256-GCM encrypted local vault keyed via `JARVIS_MASTER_KEY`. Database tables store opaque `credential_ref_id` pointers only.
- **Local Bind Only:** Postgres, Redis, Qdrant, and FastAPI bind strictly to `127.0.0.1`.

## 2. Mandatory Approval Categories (9)
Agents must pause in `WAITING_FOR_APPROVAL` and show an exact preview before:
1. `send_message` — Sending emails or messages
2. `publish_content` — Publishing public/external content
3. `delete_file` — Deleting local or remote files
4. `overwrite_file` — Overwriting existing files
5. `security_change` — Modifying security policies or permissions
6. `install_software` — Installing packages or software
7. `privileged_op` — Executing privileged OS/system actions (e.g., Clean Slate)
8. `financial_action` — Financial transactions (autonomous execution permanently blocked)
9. `sensitive_access` — Accessing sensitive personal data or camera hardware

## 3. Untrusted Data & Prompt-Injection Isolation
Web pages, RSS items, emails, documents, and external API payloads are treated strictly as untrusted data blocks, scanned by the injection guard, and stripped of tool-call authority.

## 4. Emergency Lockdown ("Protect the Core")
Immediately freezes outbound integrations, blocks elevated approvals, and logs a critical audit event until explicitly cleared by the user.
