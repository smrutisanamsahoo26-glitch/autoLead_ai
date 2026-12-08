"""Google Gemini LLM provider adapter using REST API over httpx."""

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

logger = logging.getLogger("autolead.ai.gemini")


class GeminiLLMProvider(BaseLLMProvider):
    """Adapter for Google Gemini models configured via GEMINI_API_KEY and GEMINI_MODEL."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ) -> None:
        resolved_model = model or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        super().__init__(
            ModelInfo(
                provider=self.provider_name,
                model=resolved_model,
                supports_structured_output=True,
                input_cost_per_1k_usd=Decimal("0.00010"),
                output_cost_per_1k_usd=Decimal("0.00040"),
                max_context_tokens=1048576,
            )
        )
        self._api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self._base_url = base_url.rstrip("/")

    def _post(self, request: LLMRequest, *, json_mode: bool, schema: type[SchemaT] | None = None) -> tuple[str, int, int, int]:
        if not self._api_key:
            raise ProviderNotConfiguredError("GEMINI_API_KEY is not configured.")

        url = f"{self._base_url}/models/{self._model_info.model}:generateContent"
        generation_config: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        prompt_text = request.prompt
        if json_mode and schema is not None:
            prompt_text = (
                f"{request.prompt}\n\n"
                f"Return ONLY valid JSON matching schema: {json.dumps(schema.model_json_schema())}"
            )

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
            "generationConfig": generation_config,
        }
        if request.system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}

        start = time.monotonic()
        try:
            with httpx.Client(timeout=request.timeout_seconds) as client:
                resp = client.post(
                    url,
                    headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini transport error: {type(exc).__name__}") from exc

        latency_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code == 429:
            raise ProviderRateLimitError("Gemini rate limit exceeded (429).")
        if resp.status_code >= 400:
            raise ProviderError(f"Gemini HTTP error status={resp.status_code}")

        data = resp.json()
        candidates = data.get("candidates") or []
        text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts") or []
            if parts:
                text = parts[0].get("text", "")

        usage = data.get("usageMetadata") or {}
        in_tokens = int(usage.get("promptTokenCount", 0))
        out_tokens = int(usage.get("candidatesTokenCount", 0))
        return text, in_tokens, out_tokens, latency_ms

    def generate_text(self, request: LLMRequest) -> LLMResponse:
        text, in_tok, out_tok, latency_ms = self._post(request, json_mode=False)
        cost = self.record_usage(in_tok, out_tok)
        return LLMResponse(
            provider=self._model_info.provider,
            model=self._model_info.model,
            content=text,
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            estimated_cost_usd=cost,
            finish_reason="stop",
        )

    def generate_structured(self, request: LLMRequest, schema: type[SchemaT]) -> LLMResponse:
        text, in_tok, out_tok, latency_ms = self._post(request, json_mode=True, schema=schema)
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
            finish_reason="stop",
        )

    def health_check(self) -> ProviderHealth:
        if not self._api_key:
            return ProviderHealth(
                provider=self._model_info.provider,
                model=self._model_info.model,
                healthy=False,
                detail="GEMINI_API_KEY not configured",
            )
        return ProviderHealth(
            provider=self._model_info.provider,
            model=self._model_info.model,
            healthy=True,
            detail="configured",
        )
