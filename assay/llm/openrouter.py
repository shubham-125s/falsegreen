"""OpenRouter as a second way to reach a model. Used only through the gateway (hard rule 4).

Every request is pinned to the model's own vendor, because other hosts may run a compressed
version or charge another price than config/models.yaml. For the same reason `latest` aliases
and free variants are refused: results could not be reproduced.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import anthropic
from pydantic import BaseModel

from assay.llm.bedrock import BedrockProvider
from assay.llm.gateway import AnthropicProvider, Effort, LLMError, Message, Provider, ProviderReply

URL = "https://openrouter.ai/api/v1/chat/completions"
_RETRY = {429, 502, 503}
_WAITS = (2.0, 8.0, 30.0)
_STOP = {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}

Post = Callable[[str, Mapping[str, str], bytes, float], bytes]


def _post(url: str, headers: Mapping[str, str], data: bytes, timeout: float) -> bytes:
    req = urllib.request.Request(url, data=data, headers=dict(headers), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        out: bytes = resp.read()
    return out


class OpenRouterProvider:
    def __init__(
        self,
        key: str | None = None,
        *,
        post: Post = _post,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 300.0,
    ) -> None:
        self._key = key or os.environ.get("OPENROUTER_API_KEY", "")
        self._post, self._sleep, self._timeout = post, sleep, timeout

    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply:
        if model.startswith("~") or ":" in model:
            raise LLMError(f"{model!r} is not pinned; name an exact version, no suffix")
        if not self._key:
            raise LLMError("OPENROUTER_API_KEY is not set")
        body: dict[str, Any] = {
            "model": model,
            "messages": [m.model_dump() for m in messages],
            "max_tokens": max_tokens,
            "provider": {
                "only": [model.split("/")[0]],
                "allow_fallbacks": False,
                "require_parameters": True,
            },
        }
        if effort:
            body["reasoning"] = {"effort": effort}
        if schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": anthropic.transform_schema(schema),
                },
            }
        got = self._call(json.dumps(body).encode())
        if got.get("error") or not got.get("choices"):
            raise LLMError(f"OpenRouter error: {str(got.get('error'))[:300]}")
        choice = got["choices"][0]
        finish = choice.get("finish_reason")
        return ProviderReply(
            text=choice["message"].get("content") or "",
            model=got.get("model", model),
            input_tokens=got["usage"]["prompt_tokens"],
            output_tokens=got["usage"]["completion_tokens"],  # includes reasoning
            stop_reason=_STOP.get(finish, finish),
        )

    def _call(self, data: bytes) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        for wait in (*_WAITS, None):
            try:
                reply: dict[str, Any] = json.loads(self._post(URL, headers, data, self._timeout))
                return reply
            except urllib.error.HTTPError as e:
                if e.code not in _RETRY or wait is None:
                    why = e.read().decode("utf-8", "replace")[:300]
                    raise LLMError(f"OpenRouter HTTP {e.code}: {why}") from e
                self._sleep(wait)
            except (OSError, ValueError) as e:
                # not retried: the server may have done, and billed, the work
                raise LLMError(f"OpenRouter call failed: {type(e).__name__}: {e}") from e
        raise AssertionError("unreachable")


def bedrock_client() -> anthropic.AnthropicBedrockMantle:
    """Claude on Amazon Bedrock. Credentials come from AWS: a role, a login or a Bedrock key."""
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return anthropic.AnthropicBedrockMantle(aws_region=region, timeout=300.0, max_retries=4)


def route(model: str) -> str:
    """`vendor/model`: OpenRouter; `anthropic.model` or an AWS profile such as
    `global.vendor.model`: Amazon Bedrock; a bare Claude id: Anthropic."""
    if "/" in model:
        return "openrouter"
    if model.startswith(("global.", "us.")):
        return "converse"
    return "bedrock" if model.startswith("anthropic.") else "anthropic"


class RoutingProvider:
    """Picks the provider from the model name, see `route`. A provider is created on first use,
    so a run needs only the key it uses."""

    def __init__(
        self,
        direct: Callable[[], Provider] = AnthropicProvider,
        router: Callable[[], Provider] = OpenRouterProvider,
        bedrock: Callable[[], Provider] = lambda: AnthropicProvider(bedrock_client()),
        converse: Callable[[], Provider] = BedrockProvider,
    ) -> None:
        self._make = {
            "anthropic": direct,
            "openrouter": router,
            "bedrock": bedrock,
            "converse": converse,
        }
        self._made: dict[str, Provider] = {}

    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply:
        way = route(model)
        if way not in self._made:
            self._made[way] = self._make[way]()
        return self._made[way].send(
            model=model, messages=messages, max_tokens=max_tokens, effort=effort, schema=schema
        )
