"""Executable Principal Agents and Subagents (Layer 4 — All 25 Domains)."""

from .agent_01_orchestrator import CentralOrchestratorAgent
from .agent_02_system_control import SystemControlAgent
from .agent_03_diagnostics import DiagnosticsAgent
from .agent_04_web_browser import WebBrowserAgent, validate_safe_http_url
from .agent_05_navigation import NavigationAgent, haversine_km
from .agent_06_communications import CommunicationsAgent
from .agent_07_news import NewsIntelligenceAgent
from .agent_08_weather import WeatherEnvironmentAgent
from .agent_09_finance import FinanceMarketsAgent
from .agent_10_sports import SportsIntelligenceAgent
from .agent_11_memory import MemoryKnowledgeAgent
from .agent_12_research import ResearchIntelligenceAgent
from .agent_13_scheduler import DEFAULT_ROUTINES, SchedulerRoutinesAgent
from .agent_14_wellbeing import WellbeingAccessibilityAgent
from .agent_15_interface_security import InterfaceSecurityAgent
from .agent_16_coding import CodingDevelopmentAgent
from .agent_17_computer_vision import ComputerVisionAgent
from .agent_18_engineering import EngineeringSimulationAgent
from .agent_19_automation import AutomationAgent
from .agent_20_creative import CreativeIntelligenceAgent
from .agent_21_learning import LearningEducationAgent
from .agent_22_data_intelligence import DataIntelligenceAgent
from .agent_23_integrations import IntegrationManagementAgent
from .agent_24_security_privacy import SecurityPrivacyAgent
from .agent_25_media_utilities import MediaUtilitiesAgent
from .pack_01_08 import register_agents_01_08, register_default_tools_01_08
from .pack_09_17 import register_agents_09_17, register_default_tools_09_17
from .pack_18_25 import (
    register_agents_18_25,
    register_all_25_agents,
    register_default_tools_18_25,
)

__all__ = [
    "AutomationAgent",
    "CentralOrchestratorAgent",
    "CodingDevelopmentAgent",
    "CommunicationsAgent",
    "ComputerVisionAgent",
    "CreativeIntelligenceAgent",
    "DEFAULT_ROUTINES",
    "DataIntelligenceAgent",
    "DiagnosticsAgent",
    "EngineeringSimulationAgent",
    "FinanceMarketsAgent",
    "IntegrationManagementAgent",
    "InterfaceSecurityAgent",
    "LearningEducationAgent",
    "MediaUtilitiesAgent",
    "MemoryKnowledgeAgent",
    "NavigationAgent",
    "NewsIntelligenceAgent",
    "ResearchIntelligenceAgent",
    "SchedulerRoutinesAgent",
    "SecurityPrivacyAgent",
    "SportsIntelligenceAgent",
    "SystemControlAgent",
    "WeatherEnvironmentAgent",
    "WebBrowserAgent",
    "WellbeingAccessibilityAgent",
    "haversine_km",
    "register_agents_01_08",
    "register_agents_09_17",
    "register_agents_18_25",
    "register_all_25_agents",
    "register_default_tools_01_08",
    "register_default_tools_09_17",
    "register_default_tools_18_25",
    "validate_safe_http_url",
]
