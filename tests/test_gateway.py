from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import anthropic
import pytest
from pydantic import BaseModel

from falsegreen.llm.gateway import (
    AnthropicProvider,
    Budget,
    BudgetExceeded,
    Gateway,
    LedgerEntry,
    LLMError,
    Message,
    ModelPrice,
    ProviderReply,
)
from tests.conftest import CALL_COST, GatewayFactory, ScriptedProvider

MSGS = [Message(role="user", content="hello")]
REPO_CONFIG = Path(__file__).resolve().parents[1] / "config"


class Verdict(BaseModel):
    verdict: Literal["trust", "review", "reject"]


def ledger(gateway: Gateway) -> list[LedgerEntry]:
    lines = gateway.ledger_path.read_text(encoding="utf-8").splitlines()
    return [LedgerEntry.model_validate_json(line) for line in lines]


def seed_ledger(gateway: Gateway, run_id: str, cost: float, instance_id: str | None = None) -> None:
    entry = LedgerEntry(
        ts=datetime.now(UTC),
        run_id=run_id,
        instance_id=instance_id,
        model="m",
        input_tokens=0,
        output_tokens=0,
        cost_usd=cost,
        cached=False,
        cache_key="seed",
    )
    gateway.ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with gateway.ledger_path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


# --- Acceptance: a call that would exceed the budget raises and is not sent ---


def test_call_over_budget_raises_and_is_not_sent(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway(Budget(total_usd=0.001, per_run_usd=5, per_instance_usd=5))
    # Worst case output alone is 1000 tokens * $2/M = $0.002 > $0.001.
    with pytest.raises(BudgetExceeded, match="total"):
        gateway.complete(MSGS, "m", max_tokens=1000)
    assert provider.calls == []
    assert not gateway.ledger_path.exists()


@pytest.mark.parametrize(
    ("seed_run", "seed_instance", "cost", "cap"),
    [
        ("other-run", None, 49.9995, "total"),
        ("r1", None, 4.9995, "run"),
        ("r1", "i1", 0.2495, "instance"),
    ],
)
def test_each_cap_blocks_using_ledger_spend(
    make_gateway: GatewayFactory,
    seed_run: str,
    seed_instance: str | None,
    cost: float,
    cap: str,
) -> None:
    gateway, provider = make_gateway()
    seed_ledger(gateway, seed_run, cost, seed_instance)
    with pytest.raises(BudgetExceeded, match=cap):
        gateway.complete(MSGS, "m", max_tokens=1000, instance_id="i1")
    assert provider.calls == []


def test_instance_cap_is_scoped_to_that_instance(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway()
    seed_ledger(gateway, "r1", 0.2495, "i1")
    gateway.complete(MSGS, "m", max_tokens=1000, instance_id="i2")
    assert len(provider.calls) == 1


# --- Acceptance: identical call twice hits the cache and costs $0 the second time ---


def test_identical_call_hits_cache_and_costs_nothing(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway()
    first = gateway.complete(MSGS, "m")
    second = gateway.complete(MSGS, "m")

    assert len(provider.calls) == 1
    assert not first.cached
    assert first.cost_usd == pytest.approx(CALL_COST)
    assert second.cached
    assert second.cost_usd == 0.0
    assert second.text == first.text
    assert [e.cost_usd for e in ledger(gateway)] == [pytest.approx(CALL_COST), 0.0]


def test_cache_hit_is_allowed_when_budget_is_spent(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway()
    gateway.complete(MSGS, "m")
    seed_ledger(gateway, "r1", 5.0)
    assert gateway.complete(MSGS, "m").cached
    assert len(provider.calls) == 1


def test_different_params_miss_the_cache(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway()
    gateway.complete(MSGS, "m", max_tokens=100)
    gateway.complete(MSGS, "m", max_tokens=200)
    gateway.complete(MSGS, "m", max_tokens=100, effort="low")
    assert len(provider.calls) == 3


# --- Accounting, structured output, failures ---


def test_ledger_records_tokens_cost_run_and_instance(make_gateway: GatewayFactory) -> None:
    gateway, _ = make_gateway()
    gateway.complete(MSGS, "m", instance_id="i7")
    (entry,) = ledger(gateway)
    assert (entry.run_id, entry.instance_id, entry.model) == ("r1", "i7", "m")
    assert (entry.input_tokens, entry.output_tokens) == (100, 50)
    assert entry.cost_usd == pytest.approx(CALL_COST)
    assert not entry.cached


def test_long_prompt_price_tier() -> None:
    price = ModelPrice(
        input_per_mtok=0.1,
        output_per_mtok=0.5,
        long_prompt_tokens=100_000,
        long_input_per_mtok=0.5,
        long_output_per_mtok=2.5,
    )
    assert price.cost(100_000, 1_000_000) == pytest.approx(0.01 + 0.5)
    assert price.cost(100_001, 1_000_000) == pytest.approx(100_001 * 0.5 / 1e6 + 2.5)


def test_unknown_model_is_refused_before_sending(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway()
    with pytest.raises(LLMError, match="no price"):
        gateway.complete(MSGS, "not-a-model")
    assert provider.calls == []


def test_schema_reply_is_validated(make_gateway: GatewayFactory) -> None:
    gateway, _ = make_gateway(provider=ScriptedProvider(text='{"verdict": "trust"}'))
    result = gateway.complete(MSGS, "m", Verdict)
    assert result.parsed == Verdict(verdict="trust")


def test_invalid_schema_reply_raises_but_is_billed_and_not_cached(
    make_gateway: GatewayFactory,
) -> None:
    gateway, provider = make_gateway(provider=ScriptedProvider(text='{"verdict": "maybe"}'))
    for _ in range(2):
        with pytest.raises(LLMError, match="does not fit Verdict"):
            gateway.complete(MSGS, "m", Verdict)
    assert len(provider.calls) == 2
    assert [e.cost_usd for e in ledger(gateway)] == [pytest.approx(CALL_COST)] * 2


def test_truncated_reply_is_returned_but_not_cached(make_gateway: GatewayFactory) -> None:
    gateway, provider = make_gateway(provider=ScriptedProvider(stop_reason="max_tokens"))
    assert gateway.complete(MSGS, "m").stop_reason == "max_tokens"
    gateway.complete(MSGS, "m")
    assert len(provider.calls) == 2


def test_schema_with_refusal_raises(make_gateway: GatewayFactory) -> None:
    gateway, _ = make_gateway(provider=ScriptedProvider(stop_reason="refusal"))
    with pytest.raises(LLMError, match="refusal"):
        gateway.complete(MSGS, "m", Verdict)


def test_from_config_reads_committed_budget(tmp_path: Path) -> None:
    gateway = Gateway.from_config(
        "r1",
        provider=ScriptedProvider(),
        config_dir=REPO_CONFIG,
        ledger_path=tmp_path / "ledger.jsonl",
        cache_dir=tmp_path / "cache",
    )
    assert gateway.budget == Budget(total_usd=50, per_run_usd=5, per_instance_usd=0.25)
    assert "claude-opus-5-5" in gateway.prices


# --- Anthropic adapter (stub client, no network) ---


class _StubMessages:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.kwargs = kwargs
        return SimpleNamespace(
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text='{"verdict": "reject"}'),
            ],
            usage=SimpleNamespace(input_tokens=11, output_tokens=7),
            stop_reason="end_turn",
            model="claude-opus-5-5",
        )


def test_anthropic_provider_maps_request_and_reply() -> None:
    stub = _StubMessages()
    provider = AnthropicProvider(client=cast(anthropic.Anthropic, SimpleNamespace(messages=stub)))
    reply = provider.send(
        model="claude-opus-5-5",
        messages=[Message(role="system", content="be strict"), *MSGS],
        max_tokens=64,
        effort="low",
        schema=Verdict,
    )
    assert stub.kwargs["system"] == "be strict"
    assert stub.kwargs["messages"] == [{"role": "user", "content": "hello"}]
    assert stub.kwargs["output_config"]["effort"] == "low"
    assert stub.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"verdict": "reject"}', 11, 7)


def test_a_cached_reply_still_tells_what_the_call_cost(make_gateway: GatewayFactory) -> None:
    gateway, _ = make_gateway()
    first, second = gateway.complete(MSGS, "m"), gateway.complete(MSGS, "m")
    assert first.list_cost_usd == pytest.approx(CALL_COST)
    assert second.cost_usd == 0.0 and second.list_cost_usd == pytest.approx(CALL_COST)


def test_parallel_calls_cannot_overspend_together(make_gateway: GatewayFactory) -> None:
    class Slow(ScriptedProvider):
        def send(self, **kw: Any) -> ProviderReply:
            time.sleep(0.1)
            return super().send(**kw)

    # room for one worst case (about $0.0021), not for two
    budget = Budget(total_usd=0.0022, per_run_usd=5, per_instance_usd=5)
    gateway, provider = make_gateway(budget, Slow())

    def call(i: int) -> bool:
        try:
            gateway.complete([Message(role="user", content=f"q{i}")], "m", max_tokens=1000)
        except BudgetExceeded:
            return False
        return True

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(call, range(2))) == [False, True]
    assert len(provider.calls) == 1
