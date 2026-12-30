# PROJECT J.A.R.V.I.S. — Principal Agent Registry (v5.4)

All **25 Principal Agents** and **115 executable subagents** are registered through `register_all_25_agents(runtime)` in Layer 4 (`backend/agents/domain/`) and persisted in `agents`, `subagents`, and `agent_registrations`.

| # | Agent Domain | Principal Agent | Subagents | Default Routing | Key Guardrails |
| :--- | :--- | :--- | :---: | :--- | :--- |
| 01 | `agent_01_orchestrator` | Central Orchestrator | 5 | Balanced | Zero-latency classifier + router fallback + cycle guard |
| 02 | `agent_02_system_control` | System Control Agent | 5 | Fast | Privileged ops approval-gated; Laptop Navigation ON HOLD |
| 03 | `agent_03_diagnostics` | Diagnostics Agent | 5 | Fast | Real live host OS telemetry; zero fabricated sensors |
| 04 | `agent_04_web_browser` | Web and Browser Agent | 5 | Balanced | SSRF localhost block + `PromptInjectionGuard` isolation |
| 05 | `agent_05_navigation` | Navigation and Location Agent | 4 | Fast | Exact Haversine math; honest offline traffic status |
| 06 | `agent_06_communications` | Communications Agent | 4 | Balanced | Drafts free; dispatch strictly `SEND_MESSAGE` approval-gated |
| 07 | `agent_07_news` | News Intelligence Agent | 5 | Fast | Source attribution + injection scanning on headlines |
| 08 | `agent_08_weather` | Weather and Environment Agent | 4 | Fast | WMO + AQI thresholds; honest `UNAVAILABLE` when offline |
| 09 | `agent_09_finance` | Finance and Markets Agent | 4 | Balanced | Voice Finance Tracker (`INR`); autonomous trades forbidden |
| 10 | `agent_10_sports` | Universal Sports Intelligence Agent | 5 | Fast | All global sports; honest offline reporting |
| 11 | `agent_11_memory` | Memory and Knowledge Agent | 5 | Fast | 5-layer memory, Idea Bank, habits, vault encryption |
| 12 | `agent_12_research` | Research Intelligence Agent | 5 | Advanced | Contradiction checks, zero invented citations, overnight queue |
| 13 | `agent_13_scheduler` | Scheduler and Routines Agent | 4 | Fast | 7-city IANA clocks + 8 AM / 10 PM / 2h proactive routines |
| 14 | `agent_14_wellbeing` | Wellbeing and Accessibility Agent | 4 | Fast | Strictly non-medical; blocks clinical diagnosis requests |
| 15 | `agent_15_interface_security` | Interface & Security Presentation | 5 | Fast | Enforces manual layout locks & hex theme validation |
| 16 | `agent_16_coding` | Coding and Development Agent | 5 | Advanced | Real Python AST blind-spot audit & git secret hygiene |
| 17 | `agent_17_computer_vision` | Computer Vision Agent | 5 | Balanced | `SENSITIVE_ACCESS` camera gate; zero sensitive trait inference |
| 18 | `agent_18_engineering` | Engineering and Simulation Agent | 5 | Advanced | Real Ohm/Faraday/stress math; flags approximate 3D geometry |
| 19 | `agent_19_automation` | Automation Agent | 5 | Balanced | Acyclic DAG workflow validator + immutable audit trail |
| 20 | `agent_20_creative` | Creative Intelligence Agent | 4 | Balanced | Original pure-black geometric briefs + reduced-motion plans |
| 21 | `agent_21_learning` | Learning and Education Agent | 4 | Balanced | Spaced-repetition planner + deterministic grading |
| 22 | `agent_22_data_intelligence` | Data Intelligence Agent | 5 | Advanced | Real `statistics` + z-score anomaly detection |
| 23 | `agent_23_integrations` | Integration Management Agent | 5 | Balanced | 9-stage `ConnectorStatus`; read-only guard; vaulted tokens |
| 24 | `agent_24_security_privacy` | Security and Privacy Agent | 5 | Balanced | Audit threat sweep, vault checks, Emergency Lockdown |
| 25 | `agent_25_media_utilities` | Media Utilities Agent (Non-Music) | 3 | Fast | Video utilities only; music playback disabled per v5.2 |
