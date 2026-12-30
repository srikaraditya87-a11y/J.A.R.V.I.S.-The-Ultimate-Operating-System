from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import AgentDomain, ModelRoutingProfile


class ProviderLocality(StrEnum):
    LOCAL = "local"
    CLOUD = "cloud"


class ModelMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: str = Field(..., pattern=r"^(system|user|assistant|tool)$")
    content: str


class ModelCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    context_window: int = Field(default=32_768, ge=1024)
    supports_tools: bool = True
    supports_vision: bool = False
    supports_streaming: bool = True
    coding_strength: float = Field(default=0.7, ge=0.0, le=1.0)
    reasoning_strength: float = Field(default=0.7, ge=0.0, le=1.0)


class ModelSpec(BaseModel):
    """Describes one routable model endpoint across local or hosted providers."""

    model_config = ConfigDict(frozen=True)

    spec_id: str
    provider: str
    model_name: str
    locality: ProviderLocality
    profiles: tuple[ModelRoutingProfile, ...]
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    expected_latency_ms: float = Field(default=600.0, gt=0.0)
    cost_per_1k_tokens_usd: float = Field(default=0.0, ge=0.0)
    priority_bias: float = Field(default=0.0, ge=-1.0, le=1.0)


class ModelRequest(BaseModel):
    request_id: UUID = Field(default_factory=uuid4)
    task_id: UUID | None = None
    agent_id: AgentDomain = AgentDomain.ORCHESTRATOR
    profile: ModelRoutingProfile = ModelRoutingProfile.BALANCED
    messages: list[ModelMessage] = Field(..., min_length=1)
    estimated_input_tokens: int = Field(default=512, ge=1)
    max_output_tokens: int = Field(default=1024, ge=16, le=32768)
    temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    requires_tools: bool = False
    requires_vision: bool = False
    requires_coding: bool = False
    require_local_only: bool = False
    prefer_low_cost: bool = True
    preferred_provider: str | None = None
    tools: list[dict[str, Any]] = Field(default_factory=list)
    timeout_seconds: float = Field(default=45.0, gt=0.0)


class ProviderCompletion(BaseModel):
    """Raw output returned by a single provider adapter."""

    content: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    raw_model_name: str | None = None


class AttemptRecord(BaseModel):
    spec_id: str
    provider: str
    model_name: str
    succeeded: bool
    latency_ms: float
    error: str | None = None


class ModelResponse(BaseModel):
    """Confirmed routing response (Section 11: never claims an unconfirmed model)."""

    request_id: UUID
    execution_id: UUID
    confirmed_by_router: bool = True
    provider: str
    model_name: str
    locality: ProviderLocality
    routing_profile: ModelRoutingProfile
    content: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    fallback_used: bool = False
    attempted_models: list[AttemptRecord] = Field(default_factory=list)
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RouterConfig(BaseModel):
    """Configurable local-first routing defaults loaded from .env."""

    model_config = ConfigDict(frozen=True)

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model_fast: str = "llama3.2:3b"
    ollama_model_balanced: str = "llama3.1:8b"
    ollama_model_advanced: str = "qwen2.5-coder:14b"
    ollama_api_key: str = ""
    ollama_cloud_base_url: str = "https://ollama.com"
    ollama_cloud_model_fast: str = "gemma4:31b"
    ollama_cloud_model_balanced: str = "gemma4:31b"
    ollama_cloud_model_advanced: str = "gpt-oss:120b-cloud"

    gemini_api_key: str = ""
    gemini_model_fast: str = "gemini-2.5-flash-lite"
    gemini_model_balanced: str = "gemini-2.5-flash"
    gemini_model_advanced: str = "gemini-2.5-pro"

    hosted_base_url: str = ""
    hosted_api_key: str = ""
    hosted_model_name: str = ""

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> RouterConfig:
        file_vars: dict[str, str] = {}
        if dotenv_path is not None and dotenv_path.is_file():
            for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                val = v.strip()
                if " #" in val and not (val.startswith('"') or val.startswith("'")):
                    val = val.split(" #", 1)[0].strip()
                file_vars[k.strip()] = val.strip('"').strip("'")

        def get(key: str, default: str) -> str:
            return os.environ.get(key, file_vars.get(key, default)) or default

        return cls(
            ollama_base_url=get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            ollama_model_fast=get("OLLAMA_MODEL_FAST", "llama3.2:3b"),
            ollama_model_balanced=get(
                "OLLAMA_MODEL_BALANCED", get("OLLAMA_DEFAULT_MODEL", "llama3.1:8b")
            ),
            ollama_model_advanced=get("OLLAMA_MODEL_ADVANCED", "qwen2.5-coder:14b"),
            ollama_api_key=get("OLLAMA_API_KEY", ""),
            ollama_cloud_base_url=get("OLLAMA_CLOUD_BASE_URL", "https://ollama.com"),
            ollama_cloud_model_fast=get("OLLAMA_CLOUD_MODEL_FAST", "gemma4:31b"),
            ollama_cloud_model_balanced=get("OLLAMA_CLOUD_MODEL_BALANCED", "gemma4:31b"),
            ollama_cloud_model_advanced=get("OLLAMA_CLOUD_MODEL_ADVANCED", "gpt-oss:120b-cloud"),
            gemini_api_key=get("GEMINI_API_KEY", ""),
            gemini_model_fast=get("GEMINI_MODEL_FAST", "gemini-2.5-flash-lite"),
            gemini_model_balanced=get("GEMINI_MODEL_BALANCED", "gemini-2.5-flash"),
            gemini_model_advanced=get("GEMINI_MODEL_ADVANCED", "gemini-2.5-pro"),
            hosted_base_url=get("HOSTED_LLM_BASE_URL", ""),
            hosted_api_key=get("HOSTED_LLM_API_KEY", ""),
            hosted_model_name=get("HOSTED_LLM_MODEL", ""),
        )

    def build_default_catalog(self) -> list[ModelSpec]:
        specs: list[ModelSpec] = [
            ModelSpec(
                spec_id="ollama_fast",
                provider="ollama",
                model_name=self.ollama_model_fast,
                locality=ProviderLocality.LOCAL,
                profiles=(ModelRoutingProfile.FAST,),
                capabilities=ModelCapabilities(
                    context_window=32_768,
                    supports_tools=True,
                    supports_vision=False,
                    coding_strength=0.62,
                    reasoning_strength=0.60,
                ),
                expected_latency_ms=250.0,
                cost_per_1k_tokens_usd=0.0,
                priority_bias=0.15,
            ),
            ModelSpec(
                spec_id="ollama_balanced",
                provider="ollama",
                model_name=self.ollama_model_balanced,
                locality=ProviderLocality.LOCAL,
                profiles=(ModelRoutingProfile.BALANCED, ModelRoutingProfile.FAST),
                capabilities=ModelCapabilities(
                    context_window=65_536,
                    supports_tools=True,
                    supports_vision=False,
                    coding_strength=0.78,
                    reasoning_strength=0.76,
                ),
                expected_latency_ms=550.0,
                cost_per_1k_tokens_usd=0.0,
                priority_bias=0.12,
            ),
            ModelSpec(
                spec_id="ollama_advanced",
                provider="ollama",
                model_name=self.ollama_model_advanced,
                locality=ProviderLocality.LOCAL,
                profiles=(ModelRoutingProfile.ADVANCED, ModelRoutingProfile.BALANCED),
                capabilities=ModelCapabilities(
                    context_window=65_536,
                    supports_tools=True,
                    supports_vision=False,
                    coding_strength=0.92,
                    reasoning_strength=0.86,
                ),
                expected_latency_ms=1100.0,
                cost_per_1k_tokens_usd=0.0,
                priority_bias=0.10,
            ),
        ]

        if self.ollama_api_key:
            specs.extend(
                [
                    ModelSpec(
                        spec_id="ollama_cloud_fast",
                        provider="ollama_cloud",
                        model_name=self.ollama_cloud_model_fast,
                        locality=ProviderLocality.CLOUD,
                        profiles=(ModelRoutingProfile.FAST, ModelRoutingProfile.BALANCED),
                        capabilities=ModelCapabilities(
                            context_window=128_000,
                            supports_tools=True,
                            supports_vision=True,
                            coding_strength=0.84,
                            reasoning_strength=0.84,
                        ),
                        expected_latency_ms=650.0,
                        cost_per_1k_tokens_usd=0.0004,
                    ),
                    ModelSpec(
                        spec_id="ollama_cloud_advanced",
                        provider="ollama_cloud",
                        model_name=self.ollama_cloud_model_advanced,
                        locality=ProviderLocality.CLOUD,
                        profiles=(ModelRoutingProfile.ADVANCED, ModelRoutingProfile.BALANCED),
                        capabilities=ModelCapabilities(
                            context_window=128_000,
                            supports_tools=True,
                            supports_vision=False,
                            coding_strength=0.93,
                            reasoning_strength=0.94,
                        ),
                        expected_latency_ms=1100.0,
                        cost_per_1k_tokens_usd=0.0010,
                        priority_bias=0.14,
                    ),
                ]
            )

        if self.gemini_api_key:
            specs.extend(
                [
                    ModelSpec(
                        spec_id="gemini_fast",
                        provider="gemini",
                        model_name=self.gemini_model_fast,
                        locality=ProviderLocality.CLOUD,
                        profiles=(ModelRoutingProfile.FAST,),
                        capabilities=ModelCapabilities(
                            context_window=1_000_000,
                            supports_tools=True,
                            supports_vision=True,
                            coding_strength=0.78,
                            reasoning_strength=0.76,
                        ),
                        expected_latency_ms=450.0,
                        cost_per_1k_tokens_usd=0.0002,
                    ),
                    ModelSpec(
                        spec_id="gemini_balanced",
                        provider="gemini",
                        model_name=self.gemini_model_balanced,
                        locality=ProviderLocality.CLOUD,
                        profiles=(ModelRoutingProfile.BALANCED,),
                        capabilities=ModelCapabilities(
                            context_window=1_000_000,
                            supports_tools=True,
                            supports_vision=True,
                            coding_strength=0.88,
                            reasoning_strength=0.88,
                        ),
                        expected_latency_ms=750.0,
                        cost_per_1k_tokens_usd=0.0006,
                    ),
                    ModelSpec(
                        spec_id="gemini_advanced",
                        provider="gemini",
                        model_name=self.gemini_model_advanced,
                        locality=ProviderLocality.CLOUD,
                        profiles=(ModelRoutingProfile.ADVANCED,),
                        capabilities=ModelCapabilities(
                            context_window=1_000_000,
                            supports_tools=True,
                            supports_vision=True,
                            coding_strength=0.96,
                            reasoning_strength=0.97,
                        ),
                        expected_latency_ms=1400.0,
                        cost_per_1k_tokens_usd=0.0035,
                        priority_bias=0.15,
                    ),
                ]
            )

        if self.hosted_base_url and self.hosted_model_name:
            specs.append(
                ModelSpec(
                    spec_id="hosted_custom",
                    provider="hosted_openai",
                    model_name=self.hosted_model_name,
                    locality=ProviderLocality.CLOUD,
                    profiles=(
                        ModelRoutingProfile.BALANCED,
                        ModelRoutingProfile.ADVANCED,
                    ),
                    capabilities=ModelCapabilities(
                        context_window=128_000,
                        supports_tools=True,
                        supports_vision=False,
                        coding_strength=0.85,
                        reasoning_strength=0.85,
                    ),
                    expected_latency_ms=900.0,
                    cost_per_1k_tokens_usd=0.0020,
                )
            )

        return specs
