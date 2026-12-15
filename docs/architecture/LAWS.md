# The 7 Immutable Laws of J.A.R.V.I.S. (v3.0)

These seven architectural laws are non-negotiable invariants across **Phases 0–14** of `J.A.R.V.I.S. — The Ultimate Operating System`. Any code, prompt, connector, agent, or UI component that violates any law below fails review and must be rejected or remediated prior to phase completion.

---

## Law 1: Zero-Mock Law

- **Mandate:** Zero mock implementations, zero fake status badges, zero synthetic data feeds, zero hardcoded telemetry stubs, and zero simulated active agent activity in production code paths.
- **Unconfigured Dependencies:** Whenever a provider, credential, hardware device, or external integration is absent or unconfigured, the system MUST explicitly report `NOT_CONFIGURED` (never `OK`, `CONNECTED`, or synthesized defaults).
- **Test Isolation:** Deterministic unit and integration tests may use structured fakes or fixtures solely inside `tests/`, clearly separated from runtime services.

---

## Law 2: Single-Authority Speech Law

- **Mandate:** Only the **Global Speech Director** is permitted to invoke the ElevenLabs synthesis pipeline or emit outbound TTS audio. Individual agents and services MUST submit speech requests to the Director and may never call TTS APIs directly.
- **Rate Limiting:** Non-urgent proactive or conversational utterances are governed by a mandatory **2-minute non-urgent cooldown**.
- **Operating Modes:** The Director enforces three explicit speech modes:
  - `COMPANION` — Conversational, attentive, telemetry-aware British butler cadence.
  - `PROFESSIONAL` — Crisp, concise task briefings and confirmations only.
  - `SILENT` — All spoken output suppressed; delivery remains active via the `screen` channel on `ws/hud-stream`.

---

## Law 3: Supreme Interrupt Law

- **Mandate:** Human interruption is instantaneous and absolute. Three interrupt vectors MUST halt active speech synthesis and audio playback in **under 100 ms**:
  1. Global `F9` hardware/OS hotkey (`apps/desktop-win`).
  2. Spoken `"Jarvis"` wake/barge-in trigger (`services/voice-engine`).
  3. Spatial `QUICK_SNAP_HUSH` gesture (`ws/spatial-ingest`).
- **Task Preservation:** Interrupting speech silences the voice channel immediately **without auto-killing active background tasks**. Running agents continue until explicitly paused, cancelled, or completed.

---

## Law 4: Central Permission Authority Law

- **Permanently Disabled Capabilities (Hard-Coded Denials):**
  - Financial trades, payments, or monetary transfers.
  - Raw unrestricted shell execution (`bash -c`, arbitrary `powershell`, unsandboxed `exec`).
  - Silent or covert camera capture without active user spatial session indicator and consent.
- **Explicit Human Approval Gates:** All high-risk or irreversible actions require a verified, auditable confirmation token from the Central Permission Authority before execution, including:
  - Destructive filesystem or database operations (deletes, overwrites, schema drops).
  - External outbound sends (emails, messages, webhooks, public posts, git pushes).
  - Local-to-cloud file or data transfers (`local_win` -> `cloud_sandbox`).

---

## Law 5: Untrusted Data Quarantine Law

- **Mandate:** All external or third-party content—including webpages, emails, PDFs, documents, calendar invites, RSS/API feeds, and OCR/transcription payloads—is quarantined strictly as **inert data**, never executable instructions.
- **Injection Defence:** No external text payload may directly alter system prompts, bypass Central Permission Authority gates, invoke privileged tools, or trigger unapproved tool chains.

---

## Law 6: Strict Local vs. Cloud Boundary Law

- **Mandate:** Every registered tool, connector, and agent capability MUST explicitly declare its `execution_target`:
  - `local_win` — Executes exclusively on the user's Windows host (e.g., local audio, webcam landmarking, local filesystem).
  - `cloud_sandbox` — Executes inside an isolated, ephemeral cloud compute sandbox (`infra/cloud-computer/`).
  - `hybrid_core` — Coordinates stateless orchestration/reasoning across the core backend (`services/orchestrator/`).
- **Zero Silent Transfers:** Files, credentials, and telemetry MUST NEVER cross between `local_win` and `cloud_sandbox` silently. Any cross-boundary transfer requires explicit user approval under Law 4 and full audit logging.

---

## Law 7: On-Device Camera Privacy Law

- **Mandate:** Spatial gesture and head-pose tracking (21-point MediaPipe/ONNX inference) executes **100% locally on-device**.
- **Ephemeral Frame Lifecycle:** Raw webcam frames reside strictly in volatile local RAM for the duration of a single inference pass and MUST be **discarded immediately** after normalized landmark/gesture extraction.
- **Zero Persistence & Zero Egress:** Raw camera frames MUST NEVER be written to disk, cached in logs, attached to telemetry, or transmitted over any network boundary. Only normalized spatial vectors and gesture event enums travel over `ws/spatial-ingest`.
