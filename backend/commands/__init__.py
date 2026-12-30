"""Layer 4: Structured Command Ecosystem & Priority-1 Voice Macro Registry.

Dependency rule: May ONLY import stdlib, third-party libs (pyyaml),
jarvis_contracts (Layer 0), backend.kernel (Layer 0), backend.storage (Layer 1),
backend.bus (Layer 2), backend.security (Layer 2), backend.orchestrator (Layer 3),
backend.agents (Layer 4), and backend.commands.*
"""

from .macros import MacroMatch, VoiceMacroEntry, VoiceMacroMatcher

__all__ = [
    "MacroMatch",
    "VoiceMacroEntry",
    "VoiceMacroMatcher",
]
