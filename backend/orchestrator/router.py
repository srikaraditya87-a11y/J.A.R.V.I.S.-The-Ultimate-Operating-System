from __future__ import annotations

from dataclasses import dataclass
import time
from uuid import uuid4

from jarvis_contracts import ModelRoutingProfile

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.security import LockdownController
from backend.storage import ModelExecutionEntry, ModelExecutionRepository

from .models import (
    AttemptRecord,
    ModelRequest,
    ModelResponse,
    ModelSpec,
    ProviderLocality,
)
from .providers import BaseModelProvider


class ModelRoutingError(RuntimeError):
    """Raised when no eligible provider/model succeeds for a request."""

    def __init__(self, message: str, attempts: list[AttemptRecord]) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass
class _ModelHealthStats:
    reliability_ema: float = 1.0
    observed_latency_ms: float | None = None
    consecutive_failures: int = 0
    cooldown_until_monotonic: float = 0.0


class DynamicModelRouter:
    """Section 11 multi-criteria model router with verified execution ledger and fallback."""

    def __init__(
        self,
        execution_repo: ModelExecutionRepository,
        bus: EventBus,
        *,
        lockdown: LockdownController | None = None,
        circuit_breaker_threshold: int = 3,
        circuit_cooldown_sec: float = 30.0,
    ) -> None:
        self._execution_repo = execution_repo
        self._bus = bus
        self._lockdown = lockdown
        self._cb_threshold = circuit_breaker_threshold
        self._cb_cooldown = circuit_cooldown_sec
        self._providers: dict[str, BaseModelProvider] = {}
        self._specs: dict[str, ModelSpec] = {}
        self._stats: dict[str, _ModelHealthStats] = {}
        self._started = False

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    def register_provider(self, provider: BaseModelProvider) -> None:
        self._providers[provider.provider_name] = provider

    def register_model(self, spec: ModelSpec) -> None:
        self._specs[spec.spec_id] = spec
        self._stats.setdefault(spec.spec_id, _ModelHealthStats())

    def list_models(self) -> list[ModelSpec]:
        return list(self._specs.values())

    def _is_outbound_frozen(self) -> bool:
        return bool(
            self._lockdown is not None
            and self._lockdown.is_active
            and self._lockdown.state.outbound_integrations_frozen
        )

    def rank_candidates(self, request: ModelRequest) -> list[tuple[ModelSpec, float]]:
        """Scores and ranks all eligible models against constraints and live stats."""
        now = time.monotonic()
        enforce_local = request.require_local_only or self._is_outbound_frozen()
        scored: list[tuple[ModelSpec, float]] = []

        for spec in self._specs.values():
            if spec.provider not in self._providers:
                continue
            if enforce_local and spec.locality != ProviderLocality.LOCAL:
                continue
            if request.requires_tools and not spec.capabilities.supports_tools:
                continue
            if request.requires_vision and not spec.capabilities.supports_vision:
                continue
            if spec.capabilities.context_window < request.estimated_input_tokens:
                continue

            stats = self._stats.setdefault(spec.spec_id, _ModelHealthStats())
            if stats.cooldown_until_monotonic > now:
                continue

            score = self._score_candidate(spec, stats, request)
            scored.append((spec, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored

    @staticmethod
    def _score_candidate(
        spec: ModelSpec, stats: _ModelHealthStats, request: ModelRequest
    ) -> float:
        score = 0.0

        if spec.profiles and spec.profiles[0] == request.profile:
            score += 3.0
        elif request.profile in spec.profiles:
            score += 1.6
        else:
            score += 0.3

        if request.profile == ModelRoutingProfile.ADVANCED:
            score += spec.capabilities.reasoning_strength * 2.5
            score += spec.capabilities.coding_strength * (2.2 if request.requires_coding else 1.0)
        elif request.profile == ModelRoutingProfile.BALANCED:
            score += spec.capabilities.reasoning_strength * 1.4
            score += spec.capabilities.coding_strength * (1.8 if request.requires_coding else 0.7)
        else:
            score += spec.capabilities.reasoning_strength * 0.5

        eff_latency = stats.observed_latency_ms or spec.expected_latency_ms
        latency_weight = 2.4 if request.profile == ModelRoutingProfile.FAST else 0.9
        score += latency_weight / (1.0 + eff_latency / 500.0)

        score += stats.reliability_ema * 2.0

        if request.prefer_low_cost:
            score += 0.9 / (1.0 + spec.cost_per_1k_tokens_usd * 500.0)

        if request.preferred_provider and spec.provider == request.preferred_provider:
            score += 1.25
        score += spec.priority_bias

        return round(score, 6)

    def _record_outcome(self, spec_id: str, *, succeeded: bool, latency_ms: float) -> None:
        stats = self._stats.setdefault(spec_id, _ModelHealthStats())
        alpha = 0.3
        target = 1.0 if succeeded else 0.0
        stats.reliability_ema = round((1.0 - alpha) * stats.reliability_ema + alpha * target, 4)
        if succeeded:
            stats.consecutive_failures = 0
            stats.cooldown_until_monotonic = 0.0
            stats.observed_latency_ms = (
                latency_ms
                if stats.observed_latency_ms is None
                else round(0.7 * stats.observed_latency_ms + 0.3 * latency_ms, 2)
            )
        else:
            stats.consecutive_failures += 1
            if stats.consecutive_failures >= self._cb_threshold:
                stats.cooldown_until_monotonic = time.monotonic() + self._cb_cooldown

    async def route_and_generate(self, request: ModelRequest) -> ModelResponse:
        ranked = self.rank_candidates(request)
        if not ranked:
            reason = (
                "No local-only model candidates matched constraints."
                if (request.require_local_only or self._is_outbound_frozen())
                else "No registered model candidates matched request constraints."
            )
            raise ModelRoutingError(reason, attempts=[])

        attempts: list[AttemptRecord] = []

        for idx, (spec, _score) in enumerate(ranked):
            provider = self._providers[spec.provider]
            t0 = time.perf_counter()
            exec_id = uuid4()

            try:
                completion = await provider.generate(spec, request)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                confirmed_model = completion.raw_model_name or spec.model_name
                self._record_outcome(spec.spec_id, succeeded=True, latency_ms=latency_ms)

                attempt = AttemptRecord(
                    spec_id=spec.spec_id,
                    provider=spec.provider,
                    model_name=confirmed_model,
                    succeeded=True,
                    latency_ms=latency_ms,
                )
                attempts.append(attempt)

                await self._execution_repo.record(
                    ModelExecutionEntry(
                        execution_id=exec_id,
                        task_id=request.task_id,
                        agent_id=request.agent_id,
                        provider=spec.provider,
                        model_name=confirmed_model,
                        routing_profile=request.profile,
                        prompt_tokens=completion.prompt_tokens,
                        completion_tokens=completion.completion_tokens,
                        latency_ms=latency_ms,
                        succeeded=True,
                    )
                )

                if self._bus.is_running:
                    await self._bus.publish(
                        BusEvent(
                            stream=StreamChannel.TELEMETRY_60HZ,
                            event_type="model.routed",
                            producer="orchestrator.router",
                            payload={
                                "execution_id": str(exec_id),
                                "agent_id": request.agent_id.value,
                                "provider": spec.provider,
                                "model_name": confirmed_model,
                                "profile": request.profile.value,
                                "latency_ms": latency_ms,
                                "fallback_used": idx > 0,
                            },
                        )
                    )

                return ModelResponse(
                    request_id=request.request_id,
                    execution_id=exec_id,
                    confirmed_by_router=True,
                    provider=spec.provider,
                    model_name=confirmed_model,
                    locality=spec.locality,
                    routing_profile=request.profile,
                    content=completion.content,
                    tool_calls=completion.tool_calls,
                    prompt_tokens=completion.prompt_tokens,
                    completion_tokens=completion.completion_tokens,
                    latency_ms=latency_ms,
                    fallback_used=idx > 0,
                    attempted_models=attempts,
                )

            except Exception as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._record_outcome(spec.spec_id, succeeded=False, latency_ms=latency_ms)
                err_msg = str(exc)

                attempts.append(
                    AttemptRecord(
                        spec_id=spec.spec_id,
                        provider=spec.provider,
                        model_name=spec.model_name,
                        succeeded=False,
                        latency_ms=latency_ms,
                        error=err_msg,
                    )
                )

                await self._execution_repo.record(
                    ModelExecutionEntry(
                        execution_id=exec_id,
                        task_id=request.task_id,
                        agent_id=request.agent_id,
                        provider=spec.provider,
                        model_name=spec.model_name,
                        routing_profile=request.profile,
                        latency_ms=latency_ms,
                        succeeded=False,
                        error_detail=err_msg,
                    )
                )

        raise ModelRoutingError(
            f"All {len(attempts)} candidate model(s) failed for profile '{request.profile.value}'.",
            attempts=attempts,
        )

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "DynamicModelRouter is stopped."
        return (
            True,
            f"DynamicModelRouter active ({len(self._providers)} providers, {len(self._specs)} models).",
        )
