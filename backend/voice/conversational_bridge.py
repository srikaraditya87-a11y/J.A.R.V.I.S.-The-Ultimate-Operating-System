"""Layer 5 — Conversational Voice Bridge for Room-Aware Multi-Speaker Handling.

Bridges streaming STT transcripts, VAD silence intervals, and optional local
voiceprint embeddings into Layer 3's MultiSpeakerSocialEngine without violating
the strict downward-only 7-layer architecture.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Awaitable, Callable, Dict, Optional, Sequence, Tuple

from backend.orchestrator.social_awareness import (
    MultiSpeakerSocialEngine,
    OrationStyleProfile,
    SocialDecision,
    SpeakerRole,
)

_WAKE_PREFIX_PATTERN = re.compile(
    r"\b(hey\s+jarvis|jarvis|hey\s+j|j)\b",
    re.IGNORECASE,
)


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class LightweightSpeakerIdentifier:
    """100% local speaker matcher (owner vs. numbered guests).

    Accepts any compact numeric voice embedding (e.g., MFCC mean vector,
    pitch/spectral summary, or external local diarization embedding).
    """

    def __init__(self, owner_threshold: float = 0.80, guest_match_threshold: float = 0.78) -> None:
        self._owner_embedding: Optional[Tuple[float, ...]] = None
        self._guest_embeddings: Dict[str, Tuple[float, ...]] = {}
        self._owner_threshold = owner_threshold
        self._guest_match_threshold = guest_match_threshold

    def enroll_owner(self, embedding: Sequence[float]) -> None:
        self._owner_embedding = tuple(float(x) for x in embedding)

    def clear_guests(self) -> None:
        self._guest_embeddings.clear()

    def identify(
        self,
        embedding: Optional[Sequence[float]],
        explicit_speaker_id: Optional[str] = None,
        explicit_role: Optional[SpeakerRole] = None,
    ) -> Tuple[str, SpeakerRole]:
        if explicit_speaker_id and explicit_role:
            return explicit_speaker_id, explicit_role

        if embedding is None or self._owner_embedding is None:
            return (explicit_speaker_id or "owner"), (explicit_role or SpeakerRole.OWNER)

        vec = tuple(float(x) for x in embedding)
        if _cosine_similarity(vec, self._owner_embedding) >= self._owner_threshold:
            return "owner", SpeakerRole.OWNER

        best_guest: Optional[str] = None
        best_score = -1.0
        for guest_id, guest_vec in self._guest_embeddings.items():
            score = _cosine_similarity(vec, guest_vec)
            if score > best_score:
                best_score = score
                best_guest = guest_id

        if best_guest and best_score >= self._guest_match_threshold:
            return best_guest, SpeakerRole.GUEST

        new_guest_id = f"guest_{len(self._guest_embeddings) + 1}"
        self._guest_embeddings[new_guest_id] = vec
        return new_guest_id, SpeakerRole.GUEST


@dataclass(frozen=True)
class ConversationalTurnResult:
    decision: SocialDecision
    spoken_text: Optional[str]
    was_anti_stall_rewritten: bool = False


class ConversationalVoiceBridge:
    """Connects Layer 5 voice pipeline events to Layer 3 social awareness."""

    def __init__(
        self,
        engine: Optional[MultiSpeakerSocialEngine] = None,
        speaker_id_service: Optional[LightweightSpeakerIdentifier] = None,
        llm_responder: Optional[Callable[[SocialDecision, str], Awaitable[str]]] = None,
        tts_emitter: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> None:
        self.engine = engine or MultiSpeakerSocialEngine()
        self.speakers = speaker_id_service or LightweightSpeakerIdentifier()
        self._llm_responder = llm_responder
        self._tts_emitter = tts_emitter

    def apply_custom_oration_profile(self, profile_dict: Dict[str, object]) -> None:
        """Hot-swap the phrasing/tone bank later without restarting."""
        self.engine.composer.update_style(OrationStyleProfile.from_dict(profile_dict))

    def on_stand_down(self) -> int:
        self.speakers.clear_guests()
        return self.engine.stand_down()

    def on_lockdown_changed(self, active: bool) -> int:
        if active:
            self.speakers.clear_guests()
        return self.engine.set_lockdown(active)

    async def handle_transcript(
        self,
        transcript: str,
        *,
        voice_embedding: Optional[Sequence[float]] = None,
        explicit_speaker_id: Optional[str] = None,
        explicit_role: Optional[SpeakerRole] = None,
        wake_word_triggered: bool = False,
        trailing_silence_ms: int = 800,
        is_critical_alert: bool = False,
    ) -> ConversationalTurnResult:
        """Process a finalized STT utterance from anyone in the room."""
        speaker_id, speaker_role = self.speakers.identify(
            embedding=voice_embedding,
            explicit_speaker_id=explicit_speaker_id,
            explicit_role=explicit_role,
        )

        addressed = wake_word_triggered or bool(_WAKE_PREFIX_PATTERN.search(transcript))

        decision = self.engine.process_turn(
            speaker_id=speaker_id,
            speaker_role=speaker_role,
            text=transcript,
            addressed_to_assistant=addressed,
            trailing_silence_ms=trailing_silence_ms,
            is_critical_alert=is_critical_alert,
        )

        if not decision.should_speak:
            return ConversationalTurnResult(decision=decision, spoken_text=None)

        # Sensitive probe from guest -> use immediate dry deflection directly (zero LLM leak risk)
        if decision.situation.value == "guest_sensitive_probe":
            final_text = decision.fast_ack_oration
            await self._speak(final_text)
            self.engine.record_assistant_reply(final_text)
            return ConversationalTurnResult(decision=decision, spoken_text=final_text)

        raw_reply: str
        if self._llm_responder is not None:
            raw_reply = await self._llm_responder(decision, transcript)
        else:
            raw_reply = decision.fast_ack_oration

        cleaned_reply = self.engine.composer.enforce_anti_stall(raw_reply, decision)
        rewritten = cleaned_reply != raw_reply.strip()

        await self._speak(cleaned_reply)
        self.engine.record_assistant_reply(cleaned_reply)

        return ConversationalTurnResult(
            decision=decision,
            spoken_text=cleaned_reply,
            was_anti_stall_rewritten=rewritten,
        )

    async def _speak(self, text: str) -> None:
        if not self._tts_emitter or not text:
            return
        self.engine.set_assistant_speaking(True)
        try:
            await self._tts_emitter(text)
        finally:
            self.engine.set_assistant_speaking(False)
