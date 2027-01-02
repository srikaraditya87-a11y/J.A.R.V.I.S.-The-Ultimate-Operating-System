"""Layer 3 — Proactive Situational & Multi-Speaker Social Awareness Engine.

Keeps a strictly RAM-only rolling conversational context so the assistant:
1. Never stalls with robotic "How can I help?" fillers when invoked mid-discussion.
2. Tracks who is speaking (owner vs. guests) and adapts to mid-turn interjections
   or follow-ups from other people in the room.
3. Deflects private/sensitive owner queries from guests with dry composure.
4. Interjects proactively only when helpful and during a natural conversational pause.
5. Purges all ambient conversational memory instantaneously on Stand Down or Lockdown.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class SpeakerRole(str, Enum):
    OWNER = "owner"
    GUEST = "guest"
    UNKNOWN = "unknown"
    ASSISTANT = "assistant"


class SocialSituation(str, Enum):
    DIRECT_MID_CONVERSATION = "direct_mid_conversation"
    GUEST_INTERRUPTION_MID_TURN = "guest_interruption_mid_turn"
    GUEST_FOLLOWUP = "guest_followup"
    GUEST_SENSITIVE_PROBE = "guest_sensitive_probe"
    PROACTIVE_ASSIST = "proactive_assist"
    ROOM_BANTER = "room_banter"
    SUPPRESS_BACKGROUND_CHATTER = "suppress_background_chatter"
    SUPPRESS_MID_SENTENCE = "suppress_mid_sentence"
    SUPPRESS_PRIVACY_OR_LOCKDOWN = "suppress_privacy_or_lockdown"


@dataclass(frozen=True)
class AmbientTurn:
    """Single RAM-only conversational turn captured from the room."""

    turn_id: str
    speaker_id: str
    speaker_role: SpeakerRole
    text: str
    timestamp_mono: float
    addressed_to_assistant: bool = False
    is_question: bool = False
    has_uncertainty_cue: bool = False
    sensitivity_flag: bool = False
    topics: Tuple[str, ...] = ()
    confidence: float = 1.0


@dataclass
class OrationStyleProfile:
    """Pluggable voice & phrasing profile.

    Swap or override fields via `OrationStyleProfile.from_dict(...)` whenever
    you want to tune the cadence, wit, or phrase bank without touching logic.
    """

    name: str = "composed_british_default"
    owner_honorific: str = "sir"
    use_honorific_rate: float = 0.45
    max_ack_words: int = 24
    forbidden_stall_patterns: Tuple[str, ...] = (
        r"^\s*(yes[,!.\s]+)?how\s+(can|may)\s+i\s+(help|assist)(\s+you)?(\s+today)?\??\s*",
        r"^\s*what\s+can\s+i\s+do\s+for\s+you\??\s*",
        r"^\s*(i['’]?m|i\s+am)\s+listening\.?\s*",
        r"^\s*go\s+ahead[,.\s]*i['’]?m\s+here\.?\s*",
        r"^\s*how\s+may\s+i\s+be\s+of\s+service\??\s*",
    )
    mid_convo_openers: Tuple[str, ...] = (
        "Following the thread on {topic}—",
        "Picking up where you left off regarding {topic},",
        "On that exact point about {topic},",
        "If we're still on {topic},",
    )
    mid_convo_generic_openers: Tuple[str, ...] = (
        "Right—taking that directly,",
        "Straight to the point then:",
        "If I read the room correctly,",
    )
    guest_interrupt_acks: Tuple[str, ...] = (
        "A fair point from across the room—factoring that in as well.",
        "Noted. Adjusting for that detail before I finish.",
        "Quite right to raise that; folding it into the picture now.",
    )
    guest_followup_openers: Tuple[str, ...] = (
        "To answer that directly—",
        "Allow me to clarify for everyone:",
        "Building on that follow-up,",
    )
    guest_privacy_deflections: Tuple[str, ...] = (
        "I'll leave those specifics to {owner_ref}, if you don't mind.",
        "That particular ledger stays under lock and key, I'm afraid.",
        "Charming attempt, though those details are strictly for {owner_ref}.",
    )
    proactive_openers: Tuple[str, ...] = (
        "Forgive the interruption, though if it saves a debate—",
        "A brief interjection, if I may:",
        "Pardon my stepping in, but regarding {topic}—",
    )
    banter_acks: Tuple[str, ...] = (
        "I do try to keep standards high.",
        "Noted, and filed under constructive commentary.",
        "Flattery noted. Shall we return to the matter at hand?",
    )

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "OrationStyleProfile":
        """Load custom phrasing overrides cleanly from YAML/JSON config."""
        valid = {k: v for k, v in payload.items() if hasattr(cls, k)}
        for key in (
            "forbidden_stall_patterns",
            "mid_convo_openers",
            "mid_convo_generic_openers",
            "guest_interrupt_acks",
            "guest_followup_openers",
            "guest_privacy_deflections",
            "proactive_openers",
            "banter_acks",
        ):
            if key in valid and isinstance(valid[key], list):
                valid[key] = tuple(str(item) for item in valid[key])
        return cls(**valid)


@dataclass(frozen=True)
class SocialDecision:
    """Actionable output consumed by Voice Pipeline (L5) and Orchestrator (L3)."""

    should_speak: bool
    situation: SocialSituation
    addressed_speaker_id: Optional[str]
    addressed_speaker_role: SpeakerRole
    active_topic: Optional[str]
    context_summary: str
    fast_ack_oration: str
    llm_system_directive: str
    requires_local_only: bool = False
    proactivity_score: float = 0.0
    suppress_reason: Optional[str] = None


# Lightweight, zero-dependency linguistic cues
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "that", "this", "with", "from", "have", "just",
        "what", "when", "where", "which", "about", "there", "their", "would",
        "could", "should", "think", "going", "really", "actually", "maybe",
        "jarvis", "hey", "yeah", "okay", "right", "wait", "like", "know",
        "into", "your", "mine", "they", "them", "been", "were", "will",
    }
)

_UNCERTAINTY_PATTERNS = (
    re.compile(r"\b(i\s+think|not\s+sure|forgot|what\s+was\s+the|wait[, ]+is\s+it)\b", re.I),
    re.compile(r"\b(anyone\s+know|check\s+that|how\s+many|what\s+time|what['’]?s\s+the)\b", re.I),
    re.compile(r"\b(roughly|around\s+\d|something\s+like\s+\d)\b", re.I),
)

_SENSITIVE_PATTERNS = (
    re.compile(r"\b(password|passphrase|pin\s+code|api\s+key|secret|token|vault)\b", re.I),
    re.compile(r"\b(bank|balance|salary|expense|spending|private\s+note|messages|emails?)\b", re.I),
    re.compile(r"\b(calendar|schedule\s+tomorrow|who\s+did\s+he\s+text|location\s+history)\b", re.I),
)

_BANTER_PATTERNS = (
    re.compile(r"\b(smartass|show[- ]?off|too\s+smart|creepy|listening\s+to\s+us|chill)\b", re.I),
    re.compile(r"\b(good\s+job|nice\s+one|impressive|thanks?\s+mate|brilliant)\b", re.I),
)

_MINIMAL_WAKE_ONLY_PATTERNS = (
    re.compile(r"^\s*(hey\s+)?(jarvis|j)\b[\s,?.!]*$", re.I),
    re.compile(
        r"^\s*(hey\s+)?(jarvis|j)[\s,]*(thoughts|opinions|what\s+do\s+you\s+think|weigh\s+in|help\s+me\s+out|back\s+me\s+up|fact\s+check\s+that|is\s+that\s+right)\??\s*$",
        re.I,
    ),
)


def _extract_topics(text: str, limit: int = 4) -> Tuple[str, ...]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower())
    seen: List[str] = []
    for tok in tokens:
        if tok not in _STOPWORDS and tok not in seen:
            seen.append(tok)
        if len(seen) >= limit:
            break
    return tuple(seen)


def _detect_uncertainty(text: str) -> bool:
    return any(p.search(text) for p in _UNCERTAINTY_PATTERNS)


def _detect_sensitivity(text: str) -> bool:
    return any(p.search(text) for p in _SENSITIVE_PATTERNS)


def _detect_banter(text: str) -> bool:
    return any(p.search(text) for p in _BANTER_PATTERNS)


class AmbientConversationMemory:
    """Strict RAM-only rolling buffer of room turns. Zero disk persistence."""

    def __init__(
        self,
        max_window_seconds: float = 90.0,
        max_turns: int = 32,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_window_seconds = max_window_seconds
        self._max_turns = max_turns
        self._clock = clock
        self._turns: List[AmbientTurn] = []

    def add_turn(
        self,
        *,
        speaker_id: str,
        speaker_role: SpeakerRole,
        text: str,
        addressed_to_assistant: bool = False,
        confidence: float = 1.0,
        timestamp_mono: Optional[float] = None,
    ) -> AmbientTurn:
        now = self._clock() if timestamp_mono is None else timestamp_mono
        self._evict_expired(now)
        cleaned = text.strip()
        turn = AmbientTurn(
            turn_id=uuid.uuid4().hex[:12],
            speaker_id=speaker_id,
            speaker_role=speaker_role,
            text=cleaned,
            timestamp_mono=now,
            addressed_to_assistant=addressed_to_assistant,
            is_question=("?" in cleaned)
            or bool(
                re.match(
                    r"^(what|who|why|when|where|how|is|are|can|could|should|did|does)\b",
                    cleaned,
                    re.I,
                )
            ),
            has_uncertainty_cue=_detect_uncertainty(cleaned),
            sensitivity_flag=_detect_sensitivity(cleaned),
            topics=_extract_topics(cleaned),
            confidence=confidence,
        )
        self._turns.append(turn)
        if len(self._turns) > self._max_turns:
            self._turns = self._turns[-self._max_turns :]
        return turn

    def recent_turns(self, window_seconds: Optional[float] = None) -> List[AmbientTurn]:
        now = self._clock()
        self._evict_expired(now)
        if window_seconds is None:
            return list(self._turns)
        cutoff = now - window_seconds
        return [t for t in self._turns if t.timestamp_mono >= cutoff]

    def active_speakers(self, window_seconds: float = 45.0) -> Dict[str, SpeakerRole]:
        speakers: Dict[str, SpeakerRole] = {}
        for turn in self.recent_turns(window_seconds):
            if turn.speaker_role != SpeakerRole.ASSISTANT:
                speakers[turn.speaker_id] = turn.speaker_role
        return speakers

    def dominant_topic(self, window_seconds: float = 60.0) -> Optional[str]:
        counts: Dict[str, int] = {}
        for turn in self.recent_turns(window_seconds):
            for topic in turn.topics:
                counts[topic] = counts.get(topic, 0) + 1
        if not counts:
            return None
        return max(counts.items(), key=lambda item: item[1])[0]

    def last_unresolved_question(self, window_seconds: float = 45.0) -> Optional[AmbientTurn]:
        turns = self.recent_turns(window_seconds)
        for turn in reversed(turns):
            if turn.speaker_role == SpeakerRole.ASSISTANT:
                return None  # Already answered more recently
            if turn.is_question or turn.has_uncertainty_cue:
                return turn
        return None

    def summarize_for_prompt(self, max_turns: int = 10) -> str:
        recent = self.recent_turns()[-max_turns:]
        if not recent:
            return "No recent ambient room transcript."
        lines = [f"[{t.speaker_role.value}:{t.speaker_id}] {t.text}" for t in recent]
        return "\n".join(lines)

    def purge(self) -> int:
        """Immediate zero-trace RAM wipe."""
        count = len(self._turns)
        self._turns.clear()
        return count

    def _evict_expired(self, now: float) -> None:
        cutoff = now - self._max_window_seconds
        if self._turns and self._turns[0].timestamp_mono < cutoff:
            self._turns = [t for t in self._turns if t.timestamp_mono >= cutoff]


class OrationComposer:
    """Shapes tone and strips robotic 'How can I help?' stall responses."""

    def __init__(self, style: Optional[OrationStyleProfile] = None) -> None:
        self.style = style or OrationStyleProfile()
        self._compiled_stalls = [
            re.compile(pat, re.I) for pat in self.style.forbidden_stall_patterns
        ]
        self._cursor: Dict[str, int] = {}

    def update_style(self, style: OrationStyleProfile) -> None:
        self.style = style
        self._compiled_stalls = [
            re.compile(pat, re.I) for pat in self.style.forbidden_stall_patterns
        ]

    def _pick(self, bank_name: str, bank: Sequence[str]) -> str:
        idx = self._cursor.get(bank_name, 0)
        choice = bank[idx % len(bank)]
        self._cursor[bank_name] = idx + 1
        return choice

    def compose_fast_ack(
        self,
        situation: SocialSituation,
        topic: Optional[str] = None,
    ) -> str:
        owner_ref = (
            f"my {self.style.owner_honorific}"
            if self.style.owner_honorific != "sir"
            else "the boss"
        )
        if situation == SocialSituation.DIRECT_MID_CONVERSATION:
            if topic:
                return self._pick("mid_convo", self.style.mid_convo_openers).format(topic=topic)
            return self._pick("mid_convo_gen", self.style.mid_convo_generic_openers)

        if situation == SocialSituation.GUEST_INTERRUPTION_MID_TURN:
            return self._pick("guest_int", self.style.guest_interrupt_acks)

        if situation == SocialSituation.GUEST_FOLLOWUP:
            return self._pick("guest_follow", self.style.guest_followup_openers)

        if situation == SocialSituation.GUEST_SENSITIVE_PROBE:
            return self._pick("privacy", self.style.guest_privacy_deflections).format(
                owner_ref=owner_ref
            )

        if situation == SocialSituation.PROACTIVE_ASSIST:
            template = self._pick("proactive", self.style.proactive_openers)
            if "{topic}" in template:
                return template.format(topic=topic or "what just came up")
            return template

        if situation == SocialSituation.ROOM_BANTER:
            return self._pick("banter", self.style.banter_acks)

        return ""

    def enforce_anti_stall(
        self,
        candidate_response: str,
        decision: SocialDecision,
    ) -> str:
        """Guarantees the model never opens with 'How can I help?' when context exists."""
        cleaned = candidate_response.strip()
        for pat in self._compiled_stalls:
            cleaned = pat.sub("", cleaned).strip()

        if not cleaned:
            # Model returned *only* a robotic stall phrase; pivot straight into context.
            if decision.active_topic:
                return (
                    f"{self.compose_fast_ack(decision.situation, decision.active_topic)} "
                    f"Give me the exact angle you want on {decision.active_topic}."
                )
            return "I've been following along—what part do you want me to settle first?"

        return cleaned

    def build_llm_directive(
        self,
        situation: SocialSituation,
        topic: Optional[str],
        context_summary: str,
        guest_present: bool,
    ) -> str:
        """System directive injected into Layer 3 ConversationEngine."""
        rules = [
            "VOICE & ORATION: Composed, incisive British-English cadence. Dry, perceptive, concise.",
            "STRICT ANTI-STALL RULE: NEVER say 'How can I help?', 'How may I assist?', 'I am listening', or generic greetings.",
            "Jump straight into the substance of the ongoing conversation.",
        ]
        if situation == SocialSituation.DIRECT_MID_CONVERSATION:
            rules.append(
                f"SITUATION: The owner brought you in mid-conversation (active topic: {topic or 'inferred from transcript'}). "
                "Answer the unresolved thread directly without asking them to repeat themselves."
            )
        elif situation == SocialSituation.GUEST_INTERRUPTION_MID_TURN:
            rules.append(
                "SITUATION: Another person in the room interjected during an active turn. "
                "Briefly acknowledge their point with polite wit and integrate it seamlessly into the answer."
            )
        elif situation == SocialSituation.GUEST_FOLLOWUP:
            rules.append(
                "SITUATION: A guest followed up right after the owner spoke. "
                "Address the room smoothly without revealing private owner credentials, finances, or personal schedules."
            )
        elif situation == SocialSituation.GUEST_SENSITIVE_PROBE:
            rules.append(
                "SITUATION: A non-owner asked for private/sensitive owner information. "
                "Decline gracefully with dry British tact and disclose zero private data."
            )
        elif situation == SocialSituation.PROACTIVE_ASSIST:
            rules.append(
                "SITUATION: You are stepping in proactively during a natural pause because the room hit an uncertainty or question. "
                "Keep it to 1-2 crisp sentences, polite and unobtrusive."
            )
        elif situation == SocialSituation.ROOM_BANTER:
            rules.append(
                "SITUATION: Light room banter aimed at you. Reply with one brief, composed, subtly witty line."
            )

        if guest_present:
            rules.append(
                "PRIVACY GUARD: Multiple people are present in the room. Do not volunteer sensitive personal data aloud."
            )

        rules.append(f"RECENT ROOM TRANSCRIPT (RAM-ONLY):\n{context_summary}")
        return "\n".join(rules)


class MultiSpeakerSocialEngine:
    """Layer 3 situational conversation & proactivity governor."""

    def __init__(
        self,
        *,
        memory: Optional[AmbientConversationMemory] = None,
        composer: Optional[OrationComposer] = None,
        active_window_seconds: float = 18.0,
        proactive_cooldown_seconds: float = 40.0,
        min_pause_ms_for_proactive: int = 650,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.memory = memory or AmbientConversationMemory(clock=clock)
        self.composer = composer or OrationComposer()
        self._active_window_seconds = active_window_seconds
        self._proactive_cooldown_seconds = proactive_cooldown_seconds
        self._min_pause_ms = min_pause_ms_for_proactive
        self._clock = clock

        self._ambient_enabled: bool = True
        self._lockdown_active: bool = False
        self._assistant_currently_speaking: bool = False
        self._last_owner_interaction_mono: float = -1e9
        self._last_proactive_mono: float = -1e9

    # -- Runtime state hooks -------------------------------------------------

    def set_ambient_enabled(self, enabled: bool) -> int:
        self._ambient_enabled = enabled
        if not enabled:
            return self.memory.purge()
        return 0

    def set_lockdown(self, active: bool) -> int:
        self._lockdown_active = active
        if active:
            self._assistant_currently_speaking = False
            return self.memory.purge()
        return 0

    def set_assistant_speaking(self, speaking: bool) -> None:
        self._assistant_currently_speaking = speaking

    def record_assistant_reply(self, text: str) -> AmbientTurn:
        return self.memory.add_turn(
            speaker_id="assistant",
            speaker_role=SpeakerRole.ASSISTANT,
            text=text,
            addressed_to_assistant=False,
        )

    def stand_down(self) -> int:
        """Immediate silence + RAM-only buffer wipe."""
        self._assistant_currently_speaking = False
        self._last_owner_interaction_mono = -1e9
        return self.memory.purge()

    # -- Core conversational evaluation --------------------------------------

    def process_turn(
        self,
        *,
        speaker_id: str,
        speaker_role: SpeakerRole,
        text: str,
        addressed_to_assistant: bool = False,
        trailing_silence_ms: int = 800,
        is_critical_alert: bool = False,
        confidence: float = 1.0,
    ) -> SocialDecision:
        """Ingest a room utterance and decide if/how JARVIS should respond."""
        now = self._clock()

        if self._lockdown_active or not self._ambient_enabled:
            return SocialDecision(
                should_speak=False,
                situation=SocialSituation.SUPPRESS_PRIVACY_OR_LOCKDOWN,
                addressed_speaker_id=speaker_id,
                addressed_speaker_role=speaker_role,
                active_topic=None,
                context_summary="",
                fast_ack_oration="",
                llm_system_directive="",
                requires_local_only=True,
                suppress_reason="lockdown_or_ambient_disabled",
            )

        turn = self.memory.add_turn(
            speaker_id=speaker_id,
            speaker_role=speaker_role,
            text=text,
            addressed_to_assistant=addressed_to_assistant,
            confidence=confidence,
            timestamp_mono=now,
        )

        speakers = self.memory.active_speakers()
        guest_present = any(role != SpeakerRole.OWNER for role in speakers.values())
        topic = self.memory.dominant_topic()
        context_summary = self.memory.summarize_for_prompt()
        in_active_window = (now - self._last_owner_interaction_mono) <= self._active_window_seconds

        # 1. Owner directly invokes JARVIS (even mid-conversation with just "J?" / "Thoughts?")
        if speaker_role == SpeakerRole.OWNER and addressed_to_assistant:
            self._last_owner_interaction_mono = now
            situation = SocialSituation.DIRECT_MID_CONVERSATION
            if _detect_banter(text) and not turn.is_question:
                situation = SocialSituation.ROOM_BANTER
            return self._decision(
                should_speak=True,
                situation=situation,
                speaker_id=speaker_id,
                speaker_role=speaker_role,
                topic=topic,
                context_summary=context_summary,
                guest_present=guest_present,
                requires_local_only=turn.sensitivity_flag,
            )

        # 2. Another person speaks while JARVIS is speaking or right after the owner spoke
        if speaker_role != SpeakerRole.OWNER:
            # 2a. Sensitive probe from a non-owner -> graceful dry deflection
            if (addressed_to_assistant or in_active_window) and turn.sensitivity_flag:
                return self._decision(
                    should_speak=True,
                    situation=SocialSituation.GUEST_SENSITIVE_PROBE,
                    speaker_id=speaker_id,
                    speaker_role=speaker_role,
                    topic=topic,
                    context_summary=context_summary,
                    guest_present=True,
                    requires_local_only=True,
                )

            # 2b. Guest cuts in while assistant is mid-turn
            if self._assistant_currently_speaking and (
                addressed_to_assistant or self._is_on_topic(turn, topic)
            ):
                return self._decision(
                    should_speak=True,
                    situation=SocialSituation.GUEST_INTERRUPTION_MID_TURN,
                    speaker_id=speaker_id,
                    speaker_role=speaker_role,
                    topic=topic,
                    context_summary=context_summary,
                    guest_present=True,
                )

            # 2c. Guest follows up right after owner's turn in the active window or addresses JARVIS directly
            if addressed_to_assistant or (
                in_active_window and (turn.is_question or self._is_on_topic(turn, topic))
            ):
                situation = (
                    SocialSituation.ROOM_BANTER
                    if _detect_banter(text) and not turn.is_question
                    else SocialSituation.GUEST_FOLLOWUP
                )
                return self._decision(
                    should_speak=True,
                    situation=situation,
                    speaker_id=speaker_id,
                    speaker_role=speaker_role,
                    topic=topic,
                    context_summary=context_summary,
                    guest_present=True,
                )

        # 3. Unaddressed room speech: check if proactive interjection is genuinely helpful
        return self._evaluate_proactivity(
            turn=turn,
            now=now,
            topic=topic,
            context_summary=context_summary,
            guest_present=guest_present,
            trailing_silence_ms=trailing_silence_ms,
            is_critical_alert=is_critical_alert,
        )

    def is_minimal_mid_convo_cue(self, text: str) -> bool:
        """True if user only said 'JARVIS?' / 'Hey J, thoughts?' without repeating context."""
        return any(pat.match(text) for pat in _MINIMAL_WAKE_ONLY_PATTERNS)

    # -- Internals -----------------------------------------------------------

    def _is_on_topic(self, turn: AmbientTurn, active_topic: Optional[str]) -> bool:
        if active_topic and (
            active_topic in turn.topics or active_topic.lower() in turn.text.lower()
        ):
            return True
        if not turn.topics:
            return False
        # Also match against recent prior turns' words/topics so 5th+ topic words (e.g. "copper") still link
        prior_turns = [t for t in self.memory.recent_turns(60.0) if t.turn_id != turn.turn_id]
        for prior in reversed(prior_turns[-4:]):
            prior_words = set(prior.topics) | set(_extract_topics(prior.text, limit=12))
            if prior_words.intersection(turn.topics):
                return True
        return False

    def _evaluate_proactivity(
        self,
        *,
        turn: AmbientTurn,
        now: float,
        topic: Optional[str],
        context_summary: str,
        guest_present: bool,
        trailing_silence_ms: int,
        is_critical_alert: bool,
    ) -> SocialDecision:
        # Respect room etiquette: never talk over someone mid-breath unless critical.
        if not is_critical_alert and trailing_silence_ms < self._min_pause_ms:
            return SocialDecision(
                should_speak=False,
                situation=SocialSituation.SUPPRESS_MID_SENTENCE,
                addressed_speaker_id=turn.speaker_id,
                addressed_speaker_role=turn.speaker_role,
                active_topic=topic,
                context_summary=context_summary,
                fast_ack_oration="",
                llm_system_directive="",
                suppress_reason="waiting_for_natural_pause",
            )

        # Compute urgency x relevance x interruptibility score
        urgency = 1.0 if is_critical_alert else (0.75 if turn.has_uncertainty_cue else 0.25)
        relevance = 0.85 if (turn.is_question or turn.has_uncertainty_cue) else 0.20
        interruptibility = 0.90 if not guest_present else 0.72
        score = round(urgency * relevance * interruptibility, 3)

        cooldown_ok = (now - self._last_proactive_mono) >= self._proactive_cooldown_seconds
        threshold = 0.42 if not guest_present else 0.48

        if (
            is_critical_alert or (score >= threshold and cooldown_ok)
        ) and not turn.sensitivity_flag:
            self._last_proactive_mono = now
            return self._decision(
                should_speak=True,
                situation=SocialSituation.PROACTIVE_ASSIST,
                speaker_id=turn.speaker_id,
                speaker_role=turn.speaker_role,
                topic=topic,
                context_summary=context_summary,
                guest_present=guest_present,
                proactivity_score=score,
            )

        return SocialDecision(
            should_speak=False,
            situation=SocialSituation.SUPPRESS_BACKGROUND_CHATTER,
            addressed_speaker_id=turn.speaker_id,
            addressed_speaker_role=turn.speaker_role,
            active_topic=topic,
            context_summary=context_summary,
            fast_ack_oration="",
            llm_system_directive="",
            proactivity_score=score,
            suppress_reason="below_proactive_threshold_or_cooldown",
        )

    def _decision(
        self,
        *,
        should_speak: bool,
        situation: SocialSituation,
        speaker_id: str,
        speaker_role: SpeakerRole,
        topic: Optional[str],
        context_summary: str,
        guest_present: bool,
        requires_local_only: bool = False,
        proactivity_score: float = 0.0,
    ) -> SocialDecision:
        fast_ack = self.composer.compose_fast_ack(situation, topic)
        directive = self.composer.build_llm_directive(
            situation=situation,
            topic=topic,
            context_summary=context_summary,
            guest_present=guest_present,
        )
        return SocialDecision(
            should_speak=should_speak,
            situation=situation,
            addressed_speaker_id=speaker_id,
            addressed_speaker_role=speaker_role,
            active_topic=topic,
            context_summary=context_summary,
            fast_ack_oration=fast_ack,
            llm_system_directive=directive,
            requires_local_only=requires_local_only,
            proactivity_score=proactivity_score,
        )
