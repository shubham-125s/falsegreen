"""OpenRouter adapter (no network)."""

from __future__ import annotations

import io
import json
import urllib.error
from collections.abc import Mapping
from email.message import Message as Headers
from pathlib import Path
from typing import Any

import anthropic
import pytest
from pydantic import BaseModel, ConfigDict

from assay.llm.gateway import Gateway, LLMError, Message, ProviderReply
from assay.llm.openrouter import OpenRouterProvider, RoutingProvider, bedrock_client

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config"
MSGS = [Message(role="system", content="be strict"), Message(role="user", content="hi")]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int


def body(text: str | None = '{"n": 1}', finish: str = "stop", **extra: object) -> dict[str, Any]:
    return {
        "model": "anthropic/claude-sonnet-5.5-20260928",
        "choices": [{"message": {"content": text}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
        **extra,
    }


class Post:
    def __init__(self, *replies: dict[str, Any] | Exception) -> None:
        self.replies, self.sent = list(replies), list[tuple[Mapping[str, str], dict[str, Any]]]()

    def __call__(self, url: str, headers: Mapping[str, str], data: bytes, timeout: float) -> bytes:
        self.sent.append((headers, json.loads(data)))
        got = self.replies.pop(0)
        if isinstance(got, Exception):
            raise got
        return json.dumps(got).encode()


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("u", code, "x", Headers(), io.BytesIO(b'{"error": "why"}'))


def send(post: Post, model: str = "anthropic/claude-sonnet-5.5") -> ProviderReply:
    p = OpenRouterProvider("sk-secret", post=post, sleep=lambda s: None)
    return p.send(model=model, messages=MSGS, max_tokens=64, effort="low", schema=Answer)


def test_request_and_reply_are_mapped() -> None:
    post = Post(body())
    reply = send(post)
    headers, sent = post.sent[0]
    assert headers["Authorization"] == "Bearer sk-secret"
    assert sent["messages"] == [m.model_dump() for m in MSGS]
    assert sent["max_tokens"] == 64 and sent["reasoning"] == {"effort": "low"}
    schema = sent["response_format"]["json_schema"]
    assert schema["strict"] is True and schema["schema"]["additionalProperties"] is False
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"n": 1}', 11, 7)
    assert reply.stop_reason == "end_turn"


def test_only_the_models_own_vendor_may_serve_it() -> None:
    post = Post(body(), body())
    send(post)
    send(post, "z-ai/glm-5.4")
    assert [s["provider"] for _, s in post.sent] == [
        {"only": [v], "allow_fallbacks": False, "require_parameters": True}
        for v in ("anthropic", "z-ai")
    ]


@pytest.mark.parametrize(
    "model", ["~z-ai/glm-latest", "~z-ai/glm-latest:free", "z-ai/glm-5.3:free"]
)
def test_moving_aliases_and_free_variants_are_refused(model: str) -> None:
    post = Post()
    with pytest.raises(LLMError, match="pinned"):
        send(post, model)
    assert post.sent == []


@pytest.mark.parametrize(
    ("finish", "want"), [("length", "max_tokens"), ("content_filter", "refusal")]
)
def test_an_unfinished_reply_is_not_an_end_turn(finish: str, want: str) -> None:
    assert send(Post(body(None, finish))).stop_reason == want


def test_busy_servers_are_retried_but_a_timeout_is_not() -> None:
    post = Post(http_error(429), http_error(503), body())
    assert send(post).text == '{"n": 1}' and len(post.sent) == 3
    post = Post(TimeoutError(), body())  # the server may have done, and billed, the work
    with pytest.raises(LLMError):
        send(post)
    assert len(post.sent) == 1


def test_errors_show_the_reason_and_never_the_key() -> None:
    for reply in (http_error(401), body(error={"message": "why"}, choices=[])):
        with pytest.raises(LLMError, match="why") as e:
            send(Post(reply))
        assert "sk-secret" not in str(e.value)


def test_a_missing_key_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        OpenRouterProvider().send(
            model="anthropic/claude-sonnet-5.5",
            messages=MSGS,
            max_tokens=1,
            effort=None,
            schema=None,
        )


def test_the_model_name_decides_the_route(tmp_path: Path) -> None:
    class Named:
        def __init__(self, name: str) -> None:
            self.name = name

        def send(self, *, model: str, **kw: object) -> ProviderReply:
            return ProviderReply(
                text=self.name, model=model, input_tokens=1, output_tokens=1, stop_reason="end_turn"
            )

    routed = RoutingProvider(lambda: Named("direct"), lambda: Named("router"), lambda: Named("aws"))
    gw = Gateway.from_config(
        "r", provider=routed, config_dir=REPO_CONFIG,
        ledger_path=tmp_path / "ledger", cache_dir=tmp_path / "cache",
    )  # fmt: skip
    models = ("claude-sonnet-5-5", "anthropic/claude-sonnet-5.5", "anthropic.claude-sonnet-5-5")
    assert [gw.complete(MSGS, m).text for m in models] == ["direct", "router", "aws"]
    assert gw.complete(MSGS, "z-ai/glm-5.4").cost_usd == pytest.approx(5.8e-6)


def test_bedrock_uses_the_aws_client_and_its_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "t")
    monkeypatch.setenv("AWS_REGION", "eu-north-1")
    client = bedrock_client()
    assert isinstance(client, anthropic.AnthropicBedrockMantle)
    assert "eu-north-1" in str(client.base_url)
    monkeypatch.delenv("AWS_REGION")
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    assert "us-east-1" in str(bedrock_client().base_url)
