from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
import json
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from .models import ModelRequest, ModelSpec, ProviderCompletion, ProviderLocality


class ProviderError(RuntimeError):
    """Raised when an upstream local or cloud model provider fails."""


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 45.0,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib_request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib_error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code} from {url}: {body}") from exc
    except Exception as exc:
        raise ProviderError(f"Transport error calling {url}: {exc}") from exc


def _http_get_ok(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 2.0,
) -> bool:
    req = urllib_request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            return 200 <= int(resp.status) < 300
    except Exception:
        return False


class BaseModelProvider(ABC):
    """Adapter contract for local, Gemini, hosted, and future LLM providers."""

    provider_name: str
    locality: ProviderLocality

    @abstractmethod
    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        """Executes a completion against the given model specification."""

    @abstractmethod
    async def is_available(self) -> bool:
        """Fast availability probe used by routing health checks."""


class OllamaProvider(BaseModelProvider):
    """Adapter for both local Ollama (127.0.0.1:11434) and Ollama Cloud (https://ollama.com)."""

    provider_name = "ollama"
    locality = ProviderLocality.LOCAL

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        api_key: str = "",
        *,
        provider_name: str = "ollama",
        locality: ProviderLocality = ProviderLocality.LOCAL,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key.strip()
        self.provider_name = provider_name
        self.locality = locality

    def _auth_headers(self) -> dict[str, str]:
        if not self._api_key:
            return {}
        return {"Authorization": f"Bearer {self._api_key}"}

    async def is_available(self) -> bool:
        if self.locality == ProviderLocality.CLOUD:
            return bool(self._api_key)
        return await asyncio.to_thread(
            _http_get_ok,
            f"{self._base_url}/api/tags",
            headers=self._auth_headers(),
            timeout=1.5,
        )

    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        if self.locality == ProviderLocality.CLOUD and not self._api_key:
            raise ProviderError("OLLAMA_API_KEY is required for Ollama Cloud inference.")

        payload: dict[str, Any] = {
            "model": spec.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_output_tokens,
            },
        }
        if request.tools:
            payload["tools"] = request.tools

        raw = await asyncio.to_thread(
            _http_post_json,
            f"{self._base_url}/api/chat",
            payload,
            headers=self._auth_headers(),
            timeout=request.timeout_seconds,
        )
        msg = raw.get("message") or {}
        content = str(msg.get("content") or "")
        tool_calls = list(msg.get("tool_calls") or [])
        return ProviderCompletion(
            content=content,
            tool_calls=tool_calls,
            prompt_tokens=int(raw.get("prompt_eval_count") or 0),
            completion_tokens=int(raw.get("eval_count") or 0),
            raw_model_name=str(raw.get("model") or spec.model_name),
        )


class GeminiProvider(BaseModelProvider):
    """Adapter for Gemini generateContent API using user-supplied GEMINI_API_KEY."""

    provider_name = "gemini"
    locality = ProviderLocality.CLOUD

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    async def is_available(self) -> bool:
        return bool(self._api_key)

    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        if not self._api_key:
            raise ProviderError("GEMINI_API_KEY is not configured.")

        system_parts = [m.content for m in request.messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_output_tokens,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        url = f"{self._base_url}/models/{spec.model_name}:generateContent"
        raw = await asyncio.to_thread(
            _http_post_json,
            url,
            payload,
            headers={"x-goog-api-key": self._api_key},
            timeout=request.timeout_seconds,
        )

        candidates = raw.get("candidates") or []
        if not candidates:
            raise ProviderError("Gemini returned zero candidates.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_chunks = [str(p["text"]) for p in parts if "text" in p]
        usage = raw.get("usageMetadata") or {}
        return ProviderCompletion(
            content="\n".join(text_chunks),
            prompt_tokens=int(usage.get("promptTokenCount") or 0),
            completion_tokens=int(usage.get("candidatesTokenCount") or 0),
            raw_model_name=spec.model_name,
        )


class OpenAICompatibleProvider(BaseModelProvider):
    """Adapter for user-configured hosted or self-hosted OpenAI-compatible endpoints."""

    provider_name = "hosted_openai"
    locality = ProviderLocality.CLOUD

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        *,
        provider_name: str = "hosted_openai",
        locality: ProviderLocality = ProviderLocality.CLOUD,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.provider_name = provider_name
        self.locality = locality

    async def is_available(self) -> bool:
        return bool(self._base_url)

    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        if not self._base_url:
            raise ProviderError(f"Base URL for provider '{self.provider_name}' is not configured.")

        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "model": spec.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
        }
        if request.tools:
            payload["tools"] = request.tools

        raw = await asyncio.to_thread(
            _http_post_json,
            f"{self._base_url}/chat/completions",
            payload,
            headers=headers,
            timeout=request.timeout_seconds,
        )
        choices = raw.get("choices") or []
        if not choices:
            raise ProviderError(f"Provider '{self.provider_name}' returned zero choices.")
        msg = choices[0].get("message") or {}
        usage = raw.get("usage") or {}
        return ProviderCompletion(
            content=str(msg.get("content") or ""),
            tool_calls=list(msg.get("tool_calls") or []),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            raw_model_name=str(raw.get("model") or spec.model_name),
        )
