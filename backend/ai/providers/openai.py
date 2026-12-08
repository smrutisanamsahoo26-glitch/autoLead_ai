"""OpenAI LLM provider adapter using Chat Completions REST API over httpx."""

from decimal import Decimal
import json
import logging
import os
import time
from typing import Any

import httpx

from ai.providers.base import (
    BaseLLMProvider,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    SchemaT,
)
from ai.schemas.common import LLMRequest, LLMResponse, ModelInfo, ProviderHealth

logger = logging.getLogger("autolead.ai.openai")


class OpenAILLMProvider(BaseLLMProvider):
    """Adapter for OpenAI models configured via OPENAI_API_KEY and OPENAI_MODEL."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        resolved_model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        super().__init__(
            ModelInfo(
                provider=self.provider_name,
                model=resolved_model,
                supports_structured_output=True,
                input_cost_per_1k_usd=Decimal("0.00015"),
                output_cost_per_1k_usd=Decimal("0.00060"),
                max_context_tokens=128000,
            )
        )
        self._api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self._base_url = (
            base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")

    def _post(
        self, request: LLMRequest, *, json_mode: bool, schema: type[SchemaT] | None = None
    ) -> tuple[str, int, int, int, str]:
        if not self._api_key:
            raise ProviderNotConfiguredError("OPENAI_API_KEY is not configured.")

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})

        user_prompt = request.prompt
        if json_mode and schema is not None:
            user_prompt = (
                f"{request.prompt}\n\n"
                f"Respond with JSON matching schema: {json.dumps(schema.model_json_schema())}"
            )
        messages.append({"role": "user", "content": user_prompt})

        payload: dict[str, Any] = {
            "model": self._model_info.model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        start = time.monotonic()
        try:
            with httpx.Client(timeout=request.timeout_seconds) as client:
                resp = client.post(
                    f"{self._base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("OpenAI request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenAI transport error: {type(exc).__name__}") from exc

        latency_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code == 429:
            raise ProviderRateLimitError("OpenAI rate limit exceeded (429).")
        if resp.status_code >= 400:
            raise ProviderError(f"OpenAI HTTP error status={resp.status_code}")

        data = resp.json()
        choices = data.get("choices") or []
        text = choices[0]["message"]["content"] if choices else ""
        finish_reason = choices[0].get("finish_reason", "stop") if choices else "stop"
        usage = data.get("usage") or {}
        in_tokens = int(usage.get("prompt_tokens", 0))
        out_tokens = int(usage.get("completion_tokens", 0))
        return text, in_tokens, out_tokens, latency_ms, finish_reason

    def generate_text(self, request: LLMRequest) -> LLMResponse:
        text, in_tok, out_tok, latency_ms, finish_reason = self._post(request, json_mode=False)
        cost = self.record_usage(in_tok, out_tok)
        return LLMResponse(
            provider=self._model_info.provider,
            model=self._model_info.model,
            content=text,
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            estimated_cost_usd=cost,
            finish_reason=finish_reason,
        )

    def generate_structured(self, request: LLMRequest, schema: type[SchemaT]) -> LLMResponse:
        text, in_tok, out_tok, latency_ms, finish_reason = self._post(
            request, json_mode=True, schema=schema
        )
        validated = self.validate_structured_payload(text, schema)
        cost = self.record_usage(in_tok, out_tok)
        return LLMResponse(
            provider=self._model_info.provider,
            model=self._model_info.model,
            content=text,
            structured_output=validated.model_dump(mode="json"),
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            estimated_cost_usd=cost,
            finish_reason=finish_reason,
        )

    def health_check(self) -> ProviderHealth:
        if not self._api_key:
            return ProviderHealth(
                provider=self._model_info.provider,
                model=self._model_info.model,
                healthy=False,
                detail="OPENAI_API_KEY not configured",
            )
        return ProviderHealth(
            provider=self._model_info.provider,
            model=self._model_info.model,
            healthy=True,
            detail="configured",
        )
