"""Which provider serves a model (no network)."""

from __future__ import annotations

from pathlib import Path

import anthropic
import pytest

from falsegreen.llm.gateway import Gateway, Message, ProviderReply
from falsegreen.llm.routing import RoutingProvider, bedrock_client, route

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config"
MSGS = [Message(role="user", content="hi")]


def test_the_model_name_decides_the_route(tmp_path: Path) -> None:
    class Named:
        def __init__(self, name: str) -> None:
            self.name = name

        def send(self, *, model: str, **kw: object) -> ProviderReply:
            return ProviderReply(
                text=self.name, model=model, input_tokens=1, output_tokens=1, stop_reason="end_turn"
            )

    routed = RoutingProvider(lambda: Named("direct"), lambda: Named("aws"))
    gw = Gateway.from_config(
        "r", provider=routed, config_dir=REPO_CONFIG,
        ledger_path=tmp_path / "ledger", cache_dir=tmp_path / "cache",
    )  # fmt: skip
    assert route("zai.glm-5") == route("global.moonshotai.kimi-k3.1") == "converse"
    models = ("claude-sonnet-5-5", "anthropic.claude-sonnet-5-5")
    assert [gw.complete(MSGS, m).text for m in models] == ["direct", "aws"]


def test_bedrock_uses_the_aws_client_and_its_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "t")
    monkeypatch.setenv("AWS_REGION", "eu-north-1")
    client = bedrock_client()
    assert isinstance(client, anthropic.AnthropicBedrockMantle)
    assert "eu-north-1" in str(client.base_url)
    monkeypatch.delenv("AWS_REGION")
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    assert "us-east-1" in str(bedrock_client().base_url)
