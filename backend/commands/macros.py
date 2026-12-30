from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, ConfigDict
import yaml

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    CommandDefinition,
    PersonalityProfile,
)

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_STRIP_PUNCT_RE = re.compile(r"^[\s,.;:!?\"']+|[\s,.;:!?\"']+$")


class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "nominal"


class VoiceMacroEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    definition: CommandDefinition
    category: str
    triggers: tuple[str, ...]
    response_early: str
    response_mature: str


@dataclass(frozen=True)
class MacroMatch:
    entry: VoiceMacroEntry
    matched_trigger: str
    slots: dict[str, str]
    normalized_input: str

    def render_response(
        self,
        profile: PersonalityProfile = PersonalityProfile.MATURE,
        extra_context: dict[str, Any] | None = None,
    ) -> str:
        template = (
            self.entry.response_early
            if profile == PersonalityProfile.EARLY
            else self.entry.response_mature
        )
        if not template:
            return ""
        values = _SafeFormatDict({**self.slots, **(extra_context or {})})
        return template.format_map(values)


def _normalize_utterance(text: str) -> str:
    cleaned = text.replace("\u2019", "'").replace("\u2018", "'").strip()
    cleaned = _STRIP_PUNCT_RE.sub("", cleaned)
    return " ".join(cleaned.split())


def _compile_trigger_regex(trigger: str) -> re.Pattern[str]:
    parts: list[str] = []
    last_end = 0
    for match in _PLACEHOLDER_RE.finditer(trigger):
        literal = trigger[last_end : match.start()]
        if literal:
            parts.append(re.escape(literal))
        slot_name = match.group(1)
        parts.append(f"(?P<{slot_name}>.+?)")
        last_end = match.end()

    tail = trigger[last_end:]
    if tail:
        parts.append(re.escape(tail))

    pattern_str = "^" + "".join(parts) + "$"
    return re.compile(pattern_str, re.IGNORECASE)


class VoiceMacroMatcher:
    """Loads and matches the 30 Priority-1 Voice Macros from backend/commands/voice_macros.yaml."""

    def __init__(self, entries: list[VoiceMacroEntry]) -> None:
        self._entries: dict[str, VoiceMacroEntry] = {}
        self._compiled: list[tuple[re.Pattern[str], str, VoiceMacroEntry]] = []

        for entry in entries:
            cmd_id = entry.definition.command_id
            if cmd_id in self._entries:
                raise ValueError(f"Duplicate macro command_id '{cmd_id}'.")
            self._entries[cmd_id] = entry
            for trigger in entry.triggers:
                self._compiled.append(
                    (_compile_trigger_regex(_normalize_utterance(trigger)), trigger, entry)
                )

        self._compiled.sort(
            key=lambda item: (
                "{" in item[1],
                -len(item[1]),
            )
        )

    @classmethod
    def from_yaml(cls, yaml_path: Path | None = None) -> VoiceMacroMatcher:
        path = yaml_path or (Path(__file__).resolve().parent / "voice_macros.yaml")
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        entries: list[VoiceMacroEntry] = []

        for item in raw.get("macros", []):
            approval_raw = item.get("approval_category")
            approval = ApprovalCategory(approval_raw) if approval_raw is not None else None
            responses = item.get("responses") or {}
            early = str(responses.get("early", ""))
            mature = str(responses.get("mature", ""))

            definition = CommandDefinition(
                command_id=str(item["command_id"]),
                domain=AgentDomain(str(item["owner_agent"])),
                name=str(item["name"]),
                description=str(item["description"]),
                intent_examples=tuple(str(t) for t in item.get("triggers", [])),
                handler_ref=str(item["handler_ref"]),
                approval_category=approval,
                is_priority_macro=True,
                response_template=mature,
            )
            entries.append(
                VoiceMacroEntry(
                    definition=definition,
                    category=str(item.get("category", "general")),
                    triggers=tuple(str(t) for t in item.get("triggers", [])),
                    response_early=early,
                    response_mature=mature,
                )
            )
        return cls(entries)

    def list_macros(self) -> list[VoiceMacroEntry]:
        return list(self._entries.values())

    def get(self, command_id: str) -> VoiceMacroEntry | None:
        return self._entries.get(command_id)

    def match(self, utterance: str) -> MacroMatch | None:
        normalized = _normalize_utterance(utterance)
        if not normalized:
            return None

        for regex, raw_trigger, entry in self._compiled:
            m = regex.match(normalized)
            if m is not None:
                slots = {k: v.strip() for k, v in m.groupdict().items() if v is not None}
                return MacroMatch(
                    entry=entry,
                    matched_trigger=raw_trigger,
                    slots=slots,
                    normalized_input=normalized,
                )
        return None
