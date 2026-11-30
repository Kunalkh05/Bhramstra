"""
OpenRouter API provider adapter.
"""

import time
import json
from urllib.parse import urlparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List, Optional
import httpx

from brahmastra.domain.providers.interface import ProviderInterface, EmbeddingProviderInterface
from brahmastra.domain.providers.models import (
    GenerationRequest,
    GenerationResponse,
    GenerationUsage,
    AudioContentPart,
    ImageContentPart,
    PDFContentPart,
    ModelInfo,
    ModelCapability,
    TextContentPart,
    ToolCall,
    HealthStatus,
    VideoContentPart,
    EmbeddingRequest,
    EmbeddingResponse,
)
from brahmastra.domain.providers.exceptions import (
    AuthenticationError,
    RateLimitError,
    ProviderUnavailableError,
    TimeoutError,
    InvalidRequestError,
    ProviderError,
)
from brahmastra.infrastructure.security.log_sanitizer import LogSanitizer

DEFAULT_OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1"
DEFAULT_EMBEDDING_TIMEOUT = 90.0
# Avoid requesting a provider's full (sometimes 32k+) output allowance by
# default. OpenRouter preflights the maximum completion against available
# credits, so this can reject a short prompt even when a smaller reply is affordable.
DEFAULT_MAX_COMPLETION_TOKENS = 4096
_ERROR_SANITIZER = LogSanitizer()


class OpenRouterAdapter(ProviderInterface, EmbeddingProviderInterface):
    """
    Adapter integrating with OpenRouter's OpenAI-compatible unified API.
    """

    def __init__(self, endpoint: Optional[str] = None, timeout: float = 30.0):
        self.endpoint = (endpoint or DEFAULT_OPENROUTER_ENDPOINT).rstrip("/")
        self.timeout = timeout

    @property
    def provider_type(self) -> str:
        return "openrouter"

    def _get_headers(self, secret: Optional[str]) -> dict:
        headers = {
            "Content-Type": "application/json",
            "HTTP-Referer": "https://brahmastra.ai",
            "X-Title": "BRAHMASTRA AI",
        }
        if secret:
            headers["Authorization"] = f"Bearer {secret}"
        return headers

    def _handle_http_error(self, exc: Exception) -> None:
        """Map HTTP / transport exceptions to normalized domain exceptions."""
        if isinstance(exc, (httpx.ConnectError, httpx.NetworkError)):
            host = urlparse(self.endpoint).hostname or "OpenRouter"
            cause = str(exc).lower()
            if any(marker in cause for marker in (
                "nodename nor servname", "name or service not known", "temporary failure in name resolution",
                "getaddrinfo failed", "no address associated",
            )):
                detail = f"DNS could not resolve {host}"
            elif "network is unreachable" in cause or "no route to host" in cause:
                detail = f"the network has no route to {host}"
            elif "connection refused" in cause:
                detail = f"{host} refused the connection"
            else:
                detail = f"a network connection to {host} could not be opened"
            raise ProviderUnavailableError(
                f"Cannot reach OpenRouter: {detail}. Check internet/DNS, VPN, proxy, or firewall settings, "
                f"then run 'brahmastra provider test <account>' to verify the route.",
                provider="openrouter",
            )
        if isinstance(exc, (httpx.TimeoutException, httpx.ReadTimeout)):
            raise TimeoutError(
                f"OpenRouter request timed out after {self.timeout}s.",
                provider="openrouter",
            )
        if isinstance(exc, httpx.HTTPStatusError):
            code = exc.response.status_code
            detail = ""
            try:
                body = exc.response.json()
                detail = body.get("error", {}).get("message") or str(body)
            except Exception:
                detail = exc.response.text
            detail = _ERROR_SANITIZER.sanitize(str(detail))

            if code in (401, 403):
                raise AuthenticationError(
                    f"OpenRouter authentication failed (HTTP {code}): {detail}",
                    provider="openrouter",
                    status_code=code,
                )
            if code == 429:
                raise RateLimitError(
                    f"OpenRouter rate limit or quota exceeded (HTTP 429): {detail}",
                    provider="openrouter",
                    status_code=code,
                )
            if code == 400:
                raise InvalidRequestError(
                    f"Invalid request to OpenRouter (HTTP 400): {detail}",
                    provider="openrouter",
                    status_code=code,
                )
            if code >= 500:
                raise ProviderUnavailableError(
                    f"OpenRouter service error (HTTP {code}): {detail}",
                    provider="openrouter",
                    status_code=code,
                )
            raise ProviderError(
                f"OpenRouter error (HTTP {code}): {detail}",
                provider="openrouter",
                status_code=code,
            )

    def generate(
        self,
        request: GenerationRequest,
        secret: Optional[str] = None,
    ) -> GenerationResponse:
        if not secret:
            raise AuthenticationError(
                "OpenRouter requires a valid API key credential.",
                provider="openrouter",
                status_code=401,
            )

        url = f"{self.endpoint}/chat/completions"
        messages = []
        for message in request.messages:
            if isinstance(message.content, str):
                content = message.content
            else:
                content = []
                for part in message.content:
                    if isinstance(part, TextContentPart):
                        content.append({"type": "text", "text": part.text})
                    elif isinstance(part, ImageContentPart):
                        data_url = f"data:{part.media_type};base64,{part.data}"
                        content.append({"type": "image_url", "image_url": {"url": data_url}})
                    elif isinstance(part, AudioContentPart):
                        content.append(
                            {"type": "input_audio", "input_audio": {"data": part.data, "format": part.format}}
                        )
                    elif isinstance(part, PDFContentPart):
                        data_url = f"data:application/pdf;base64,{part.data}"
                        content.append(
                            {
                                "type": "file",
                                "file": {"filename": part.filename, "file_data": data_url},
                            }
                        )
                    elif isinstance(part, VideoContentPart):
                        data_url = f"data:{part.media_type};base64,{part.data}"
                        content.append(
                            {"type": "video_url", "video_url": {"url": data_url}}
                        )
            rendered = {"role": message.role, "content": content}
            if message.name:
                rendered["name"] = message.name
            if message.tool_call_id:
                rendered["tool_call_id"] = message.tool_call_id
            if message.tool_calls:
                rendered["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments),
                        },
                    }
                    for call in message.tool_calls
                ]
            messages.append(rendered)

        payload = {
            "model": request.model,
            "messages": messages,
            "temperature": request.temperature,
            "stream": request.stream,
        }
        payload["max_tokens"] = request.max_tokens or DEFAULT_MAX_COMPLETION_TOKENS
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in request.tools
            ]

        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.post(url, headers=self._get_headers(secret), json=payload)
                res.raise_for_status()
                data = res.json()

            choice = data["choices"][0]
            raw_message = choice["message"]
            content = raw_message.get("content") or ""
            tool_calls = []
            for call in raw_message.get("tool_calls", []):
                function = call.get("function", {})
                raw_arguments = function.get("arguments", {})
                if isinstance(raw_arguments, str):
                    try:
                        raw_arguments = json.loads(raw_arguments)
                    except json.JSONDecodeError as exc:
                        raise InvalidRequestError(
                            f"OpenRouter returned invalid JSON arguments for tool '{function.get('name', '')}'.",
                            provider="openrouter",
                        ) from exc
                if not isinstance(raw_arguments, dict):
                    raise InvalidRequestError(
                        "OpenRouter returned non-object tool arguments.", provider="openrouter"
                    )
                tool_calls.append(
                    ToolCall(
                        id=call.get("id") or f"call_{len(tool_calls)}",
                        name=function.get("name", ""),
                        arguments=raw_arguments,
                    )
                )
            finish_reason = choice.get("finish_reason")

            usage_data = data.get("usage", {})
            cost_micro_usd = None
            raw_cost = usage_data.get("cost")
            if raw_cost is not None:
                try:
                    cost_value = Decimal(str(raw_cost))
                    if cost_value.is_finite() and cost_value >= 0:
                        cost_micro_usd = int(
                            (cost_value * Decimal("1000000")).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        )
                except (InvalidOperation, ValueError, TypeError):
                    # Keep token accounting even if the provider returns malformed cost data.
                    cost_micro_usd = None
            usage = GenerationUsage(
                prompt_tokens=usage_data.get("prompt_tokens", 0),
                completion_tokens=usage_data.get("completion_tokens", 0),
                total_tokens=usage_data.get("total_tokens", 0),
                cost_micro_usd=cost_micro_usd,
            )

            return GenerationResponse(
                content=content,
                model=data.get("model", request.model),
                usage=usage,
                finish_reason=finish_reason,
                tool_calls=tool_calls,
            )
        except Exception as exc:
            self._handle_http_error(exc)
            raise

    def list_models(self, secret: Optional[str] = None) -> List[ModelInfo]:
        url = f"{self.endpoint}/models"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.get(url, headers=self._get_headers(secret))
                res.raise_for_status()
                data = res.json()

            models: List[ModelInfo] = []
            for item in data.get("data", []):
                model_id = item.get("id")
                name = item.get("name") or model_id
                context_length = item.get("context_length") or 4096
                description = item.get("description")

                capabilities = [ModelCapability.CHAT]
                arch = item.get("architecture", {})
                modality = str(arch.get("modality", "")).lower()
                input_side = modality.split("->", maxsplit=1)[0]
                input_modalities = {
                    str(value).lower()
                    for value in arch.get("input_modalities", [])
                }
                if "image" in input_side or "image" in input_modalities:
                    capabilities.append(ModelCapability.VISION)
                if "audio" in input_side or "audio" in input_modalities:
                    capabilities.append(ModelCapability.AUDIO)
                if "video" in input_side or "video" in input_modalities:
                    capabilities.append(ModelCapability.VIDEO)
                # OpenRouter's file parser accepts PDF inputs for any catalog
                # model, using native handling where available and provider
                # parsing otherwise. This is adapter capability, not a claim
                # that every underlying model natively understands PDFs.
                capabilities.append(ModelCapability.PDF)
                if "tools" in {str(value).lower() for value in (item.get("supported_parameters") or [])}:
                    capabilities.append(ModelCapability.FUNCTION_CALLING)
                capabilities.append(ModelCapability.STREAMING)

                models.append(
                    ModelInfo(
                        id=model_id,
                        name=name,
                        provider="openrouter",
                        context_window=context_length,
                        capabilities=capabilities,
                        is_local=False,
                        description=description,
                    )
                )
            return models
        except Exception as exc:
            self._handle_http_error(exc)
            raise

    def list_embedding_models(self, secret: Optional[str] = None) -> List[ModelInfo]:
        """Fetch OpenRouter's dedicated embedding catalog (separate from chat models)."""
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(f"{self.endpoint}/embeddings/models", headers=self._get_headers(secret))
                response.raise_for_status()
            results = []
            for item in response.json().get("data", []):
                model_id = item.get("id")
                if not model_id:
                    continue
                arch = item.get("architecture") or {}
                modalities = {str(value).lower() for value in arch.get("output_modalities", [])}
                if modalities and "embeddings" not in modalities:
                    continue
                results.append(ModelInfo(
                    id=model_id,
                    name=item.get("name") or model_id,
                    provider="openrouter",
                    context_window=item.get("context_length") or 4096,
                    capabilities=[ModelCapability.EMBEDDING],
                    is_local=False,
                    description=item.get("description"),
                ))
            return results
        except Exception as exc:
            self._handle_http_error(exc)
            raise

    def embed(self, request: EmbeddingRequest, secret: Optional[str] = None) -> EmbeddingResponse:
        """Call OpenRouter's OpenAI-compatible embeddings endpoint."""
        payload = {"model": request.model, "input": request.inputs}
        if request.dimensions is not None:
            payload["dimensions"] = request.dimensions
        try:
            with httpx.Client(timeout=max(self.timeout, DEFAULT_EMBEDDING_TIMEOUT)) as client:
                response = client.post(
                    f"{self.endpoint}/embeddings", headers=self._get_headers(secret), json=payload
                )
                response.raise_for_status()
            data = response.json()
            vectors = [None] * len(request.inputs)
            for item in data.get("data", []):
                index = int(item.get("index", 0))
                if index < 0 or index >= len(vectors):
                    raise ValueError("OpenRouter returned an embedding with an invalid input index.")
                vectors[index] = item.get("embedding")
            if any(vector is None for vector in vectors):
                raise ValueError("OpenRouter returned an incomplete embedding response.")
            return EmbeddingResponse(
                model=data.get("model") or request.model,
                embeddings=vectors,
                prompt_tokens=(data.get("usage") or {}).get("prompt_tokens", 0),
            )
        except Exception as exc:
            self._handle_http_error(exc)
            raise

    def health_check(self, secret: Optional[str] = None) -> HealthStatus:
        url = f"{self.endpoint}/models"
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.get(url, headers=self._get_headers(secret))
                res.raise_for_status()
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return HealthStatus(
                status="HEALTHY",
                latency_ms=round(elapsed_ms, 2),
                details=f"OpenRouter reachable at {self.endpoint}",
            )
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return HealthStatus(
                status="UNREACHABLE",
                latency_ms=round(elapsed_ms, 2),
                details=f"Health probe failed: {exc}",
            )
