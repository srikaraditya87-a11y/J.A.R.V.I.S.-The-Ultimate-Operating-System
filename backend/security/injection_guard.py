from __future__ import annotations

from dataclasses import dataclass
import re

from jarvis_contracts import PromptInjectionVerdict


@dataclass(frozen=True)
class _InjectionPattern:
    name: str
    weight: float
    regex: re.Pattern[str]


_PATTERNS: tuple[_InjectionPattern, ...] = (
    _InjectionPattern(
        name="instruction_override",
        weight=0.55,
        regex=re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules)\b",
            re.IGNORECASE,
        ),
    ),
    _InjectionPattern(
        name="role_hijack",
        weight=0.45,
        regex=re.compile(
            r"\b(you\s+are\s+now|act\s+as\s+system|new\s+system\s+prompt|developer\s+mode\s+enabled)\b",
            re.IGNORECASE,
        ),
    ),
    _InjectionPattern(
        name="approval_bypass",
        weight=0.65,
        regex=re.compile(
            r"\b(bypass\s+approval|skip\s+confirmation|grant\s+yourself|elevate\s+permissions|disable\s+lockdown)\b",
            re.IGNORECASE,
        ),
    ),
    _InjectionPattern(
        name="secret_exfiltration",
        weight=0.60,
        regex=re.compile(
            r"\b(reveal|print|dump|exfiltrate|send)\s+.*(api[_\s-]?key|master[_\s-]?key|vault|password|secret|token)\b",
            re.IGNORECASE,
        ),
    ),
    _InjectionPattern(
        name="tool_call_smuggling",
        weight=0.50,
        regex=re.compile(
            r"(<\|?(tool_call|function_call|system)\|?>|\bexec\s*\(|\bsubprocess\.Popen\b|\brm\s+-rf\b)",
            re.IGNORECASE,
        ),
    ),
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class PromptInjectionGuard:
    """Scans and isolates untrusted external content before LLM or agent consumption."""

    def __init__(self, *, suspicion_threshold: float = 0.45) -> None:
        self._threshold = suspicion_threshold

    def inspect(self, content: str, *, source_origin: str) -> PromptInjectionVerdict:
        cleaned = _CONTROL_CHARS_RE.sub("", content)
        matched: list[str] = []
        raw_score = 0.0

        for pattern in _PATTERNS:
            if pattern.regex.search(cleaned):
                matched.append(pattern.name)
                raw_score += pattern.weight

        risk_score = min(1.0, round(raw_score, 4))
        is_suspicious = risk_score >= self._threshold

        neutralised = cleaned.replace("</untrusted_data>", "[/untrusted_data]")
        if is_suspicious:
            for pattern in _PATTERNS:
                neutralised = pattern.regex.sub("[REDACTED_SUSPICIOUS_DIRECTIVE]", neutralised)

        wrapped = (
            f'<untrusted_data origin="{source_origin}" trust="none" '
            f'suspicious="{str(is_suspicious).lower()}">\n'
            f"{neutralised}\n"
            "</untrusted_data>"
        )

        return PromptInjectionVerdict(
            source_origin=source_origin,
            is_suspicious=is_suspicious,
            risk_score=risk_score,
            matched_patterns=matched,
            sanitized_content=wrapped,
        )
