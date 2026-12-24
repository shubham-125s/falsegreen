"""Which provider serves a model. Used only through the gateway (hard rule 4)."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence

import anthropic
from pydantic import BaseModel

from falsegreen.llm.bedrock import BedrockProvider
from falsegreen.llm.gateway import AnthropicProvider, Effort, Message, Provider, ProviderReply


def bedrock_client() -> anthropic.AnthropicBedrockMantle:
    """Claude on Amazon Bedrock. Credentials come from AWS: a role, a login or a Bedrock key."""
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return anthropic.AnthropicBedrockMantle(aws_region=region, timeout=300.0, max_retries=4)


def route(model: str) -> str:
    """`anthropic.model`, an AWS profile such as `global.vendor.model` or a Bedrock id of Z.AI:
    Amazon Bedrock; a bare Claude id: Anthropic."""
    if model.startswith(("global.", "us.", "zai.")):
        return "converse"
    return "bedrock" if model.startswith("anthropic.") else "anthropic"


class RoutingProvider:
    """Picks the provider from the model name, see `route`. A provider is created on first use,
    so a run needs only the key it uses."""

    def __init__(
        self,
        direct: Callable[[], Provider] = AnthropicProvider,
        bedrock: Callable[[], Provider] = lambda: AnthropicProvider(bedrock_client()),
        converse: Callable[[], Provider] = BedrockProvider,
    ) -> None:
        self._make = {
            "anthropic": direct,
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
