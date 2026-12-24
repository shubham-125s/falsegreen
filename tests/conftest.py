from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from falsegreen.llm.gateway import Budget, Effort, Gateway, Message, ModelPrice, ProviderReply

# 100 input tokens at $1/M + 50 output tokens at $2/M = $0.0002 per call.
PRICES = {"m": ModelPrice(input_per_mtok=1.0, output_per_mtok=2.0)}
CALL_COST = 0.0002


class ScriptedProvider:
    """Network-free provider that returns one fixed reply and records every call."""

    def __init__(self, text: str = "ok", stop_reason: str = "end_turn") -> None:
        self.text = text
        self.stop_reason = stop_reason
        self.calls: list[dict[str, Any]] = []

    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply:
        self.calls.append({"model": model, "messages": list(messages), "max_tokens": max_tokens})
        return ProviderReply(
            text=self.text,
            model=model,
            input_tokens=100,
            output_tokens=50,
            stop_reason=self.stop_reason,
        )


GatewayFactory = Callable[..., tuple[Gateway, ScriptedProvider]]


@pytest.fixture
def make_gateway(tmp_path: Path) -> GatewayFactory:
    def make(
        budget: Budget | None = None,
        provider: ScriptedProvider | None = None,
        run_id: str = "r1",
    ) -> tuple[Gateway, ScriptedProvider]:
        provider = provider or ScriptedProvider()
        gateway = Gateway(
            provider,
            run_id=run_id,
            budget=budget or Budget(total_usd=50, per_run_usd=5, per_instance_usd=0.25),
            prices=PRICES,
            ledger_path=tmp_path / "runs" / "ledger.jsonl",
            cache_dir=tmp_path / "cache",
        )
        return gateway, provider

    return make
