from __future__ import annotations

import inspect

import pytest
from pydantic import BaseModel

from falsegreen.llm.fake import FakeLLM
from falsegreen.llm.gateway import LLM, Gateway, LLMError, Message
from tests.conftest import GatewayFactory

MSGS = [Message(role="user", content="hi")]


class Answer(BaseModel):
    n: int


# --- Acceptance: FakeLLM and the real gateway satisfy the same protocol ---


def test_fake_and_gateway_satisfy_the_same_protocol(make_gateway: GatewayFactory) -> None:
    gateway, _ = make_gateway()
    fake = FakeLLM(["x"])
    # Static check (mypy): both are assignable to LLM.
    implementations: list[LLM] = [gateway, fake]
    assert all(isinstance(impl, LLM) for impl in implementations)
    # Runtime check: identical call signatures, not just matching method names.
    expected = inspect.signature(LLM.complete)
    assert inspect.signature(Gateway.complete) == expected
    assert inspect.signature(FakeLLM.complete) == expected


def test_fake_returns_scripted_replies_in_order_and_records_calls() -> None:
    fake = FakeLLM(["a", '{"n": 3}'])
    assert fake.complete(MSGS, "m").text == "a"
    assert fake.complete(MSGS, "m", Answer).parsed == Answer(n=3)
    assert [call.model for call in fake.calls] == ["m", "m"]


def test_fake_raises_when_script_runs_out() -> None:
    with pytest.raises(LLMError, match="no scripted replies"):
        FakeLLM([]).complete(MSGS, "m")
