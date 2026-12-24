"""The only path to a language model (CONTRIBUTING.md, rule 4).

Every call is priced, checked against config/budget.yaml before it is sent,
appended to runs/ledger.jsonl after it returns, and cached on disk.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

import anthropic
import yaml
from pydantic import BaseModel, ConfigDict, NonNegativeFloat, PositiveFloat, ValidationError

Effort = Literal["low", "medium", "high", "xhigh", "max"]
DEFAULT_MAX_TOKENS = 8192


class LLMError(RuntimeError):
    """A model call could not produce a usable answer."""


class BudgetExceeded(LLMError):
    """The call was refused before sending because it could exceed a spending limit."""


class Message(BaseModel):
    model_config = ConfigDict(frozen=True)
    role: Literal["system", "user", "assistant"]
    content: str


class Completion(BaseModel):
    text: str
    parsed: BaseModel | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float  # spent by this call: 0 if cached
    list_cost_usd: float = 0.0  # what the call costs, or cost when its reply was cached
    cached: bool
    stop_reason: str | None


@runtime_checkable
class LLM(Protocol):
    def complete(
        self,
        messages: Sequence[Message],
        model: str,
        schema: type[BaseModel] | None = None,
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        effort: Effort | None = None,
        instance_id: str | None = None,
    ) -> Completion: ...


class Budget(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    total_usd: PositiveFloat
    per_run_usd: PositiveFloat
    per_instance_usd: PositiveFloat


class ModelPrice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    input_per_mtok: NonNegativeFloat
    output_per_mtok: NonNegativeFloat
    long_prompt_tokens: int | None = None
    long_input_per_mtok: NonNegativeFloat | None = None
    long_output_per_mtok: NonNegativeFloat | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        rate_in, rate_out = self.input_per_mtok, self.output_per_mtok
        if self.long_prompt_tokens is not None and input_tokens > self.long_prompt_tokens:
            rate_in = self.long_input_per_mtok or rate_in
            rate_out = self.long_output_per_mtok or rate_out
        return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000


class LedgerEntry(BaseModel):
    ts: datetime
    run_id: str
    instance_id: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cached: bool
    cache_key: str


class ProviderReply(BaseModel):
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    stop_reason: str | None


class Provider(Protocol):
    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply: ...


class AnthropicProvider:
    """Adapter over the official SDK, which supplies retries with backoff and timeouts."""

    def __init__(
        self,
        client: anthropic.Anthropic | anthropic.AnthropicBedrockMantle | None = None,
        *,
        timeout: float = 300.0,
    ) -> None:
        self._client = client or anthropic.Anthropic(timeout=timeout, max_retries=4)

    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply:
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [
                {"role": m.role, "content": m.content} for m in messages if m.role != "system"
            ],
        }
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        if system:
            kwargs["system"] = system
        output_config: dict[str, Any] = {}
        if effort:
            output_config["effort"] = effort
        if schema:
            output_config["format"] = {
                "type": "json_schema",
                "schema": anthropic.transform_schema(schema),
            }
        if output_config:
            kwargs["output_config"] = output_config
        response = self._client.messages.create(**kwargs)
        return ProviderReply(
            text="".join(block.text for block in response.content if block.type == "text"),
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            stop_reason=response.stop_reason,
        )


class Gateway:
    def __init__(
        self,
        provider: Provider,
        *,
        run_id: str,
        budget: Budget,
        prices: Mapping[str, ModelPrice],
        ledger_path: Path = Path("runs/ledger.jsonl"),
        cache_dir: Path = Path(".cache/llm"),
    ) -> None:
        self.provider = provider
        self.run_id = run_id
        self.budget = budget
        self.prices = dict(prices)
        self.ledger_path = ledger_path
        self.cache_dir = cache_dir
        self._lock = threading.Lock()

    @classmethod
    def from_config(
        cls,
        run_id: str,
        *,
        provider: Provider | None = None,
        config_dir: Path = Path("config"),
        ledger_path: Path = Path("runs/ledger.jsonl"),
        cache_dir: Path = Path(".cache/llm"),
    ) -> Gateway:
        budget = Budget.model_validate(_load_yaml(config_dir / "budget.yaml"))
        prices = {
            name: ModelPrice.model_validate(spec)
            for name, spec in _load_yaml(config_dir / "models.yaml").items()
        }
        return cls(
            provider or AnthropicProvider(),
            run_id=run_id,
            budget=budget,
            prices=prices,
            ledger_path=ledger_path,
            cache_dir=cache_dir,
        )

    def complete(
        self,
        messages: Sequence[Message],
        model: str,
        schema: type[BaseModel] | None = None,
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        effort: Effort | None = None,
        instance_id: str | None = None,
    ) -> Completion:
        price = self.prices.get(model)
        if price is None:
            raise LLMError(f"no price for model {model!r} in config/models.yaml; refusing to call")
        # One call at a time: otherwise parallel calls pass the budget check together.
        with self._lock:
            return self._complete(messages, model, price, schema, max_tokens, effort, instance_id)

    def _complete(
        self,
        messages: Sequence[Message],
        model: str,
        price: ModelPrice,
        schema: type[BaseModel] | None,
        max_tokens: int,
        effort: Effort | None,
        instance_id: str | None,
    ) -> Completion:
        key = _cache_key(model, messages, schema, max_tokens, effort)

        cache_file = self.cache_dir / f"{key}.json"
        if cache_file.exists():
            reply = ProviderReply.model_validate_json(cache_file.read_text(encoding="utf-8"))
            self._log(reply, 0.0, cached=True, key=key, instance_id=instance_id)
            return _finish(reply, schema, price, cached=True)

        # Worst case: the prompt estimate plus every allowed output token (thinking included).
        worst_case = price.cost(_estimate_input_tokens(messages, schema), max_tokens)
        self._check_budget(worst_case, instance_id)
        reply = self.provider.send(
            model=model, messages=messages, max_tokens=max_tokens, effort=effort, schema=schema
        )
        cost = price.cost(reply.input_tokens, reply.output_tokens)
        # Bill before validating, so a reply that fails validation is still accounted for.
        self._log(reply, cost, cached=False, key=key, instance_id=instance_id)
        completion = _finish(reply, schema, price, cached=False)
        if reply.stop_reason == "end_turn":  # never cache refusals or truncated replies
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = cache_file.with_suffix(".tmp")
            tmp.write_text(reply.model_dump_json(), encoding="utf-8")
            tmp.replace(cache_file)
        return completion

    def _check_budget(self, estimate: float, instance_id: str | None) -> None:
        total = run = instance = 0.0
        for entry in self._read_ledger():
            total += entry.cost_usd
            if entry.run_id == self.run_id:
                run += entry.cost_usd
                if instance_id is not None and entry.instance_id == instance_id:
                    instance += entry.cost_usd
        checks = [("total", total, self.budget.total_usd), ("run", run, self.budget.per_run_usd)]
        if instance_id is not None:
            checks.append(("instance", instance, self.budget.per_instance_usd))
        for name, spent, limit in checks:
            if spent + estimate > limit:
                raise BudgetExceeded(
                    f"{name} budget: spent ${spent:.4f} + worst case ${estimate:.4f}"
                    f" > limit ${limit:.2f}; call not sent"
                )

    def _read_ledger(self) -> list[LedgerEntry]:
        # shortcut: rereads the whole ledger per call and appends without a file lock;
        # fine for one process and thousands of lines, add an index/lock for parallel runs.
        if not self.ledger_path.exists():
            return []
        with self.ledger_path.open(encoding="utf-8") as f:
            return [LedgerEntry.model_validate_json(line) for line in f if line.strip()]

    def _log(
        self, reply: ProviderReply, cost: float, *, cached: bool, key: str, instance_id: str | None
    ) -> None:
        entry = LedgerEntry(
            ts=datetime.now(UTC),
            run_id=self.run_id,
            instance_id=instance_id,
            model=reply.model,
            input_tokens=0 if cached else reply.input_tokens,
            output_tokens=0 if cached else reply.output_tokens,
            cost_usd=cost,
            cached=cached,
            cache_key=key,
        )
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as f:
            f.write(entry.model_dump_json() + "\n")


def _finish(
    reply: ProviderReply, schema: type[BaseModel] | None, price: ModelPrice, *, cached: bool
) -> Completion:
    parsed = None
    if schema is not None:
        if reply.stop_reason != "end_turn":
            raise LLMError(f"no structured output: stop_reason={reply.stop_reason}")
        try:
            parsed = schema.model_validate_json(reply.text)
        except ValidationError as e:
            raise LLMError(f"reply does not fit {schema.__name__}: {e}") from e
    cost = price.cost(reply.input_tokens, reply.output_tokens)
    return Completion(
        text=reply.text,
        parsed=parsed,
        model=reply.model,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        cost_usd=0.0 if cached else cost,
        list_cost_usd=cost,
        cached=cached,
        stop_reason=reply.stop_reason,
    )


def _cache_key(
    model: str,
    messages: Sequence[Message],
    schema: type[BaseModel] | None,
    max_tokens: int,
    effort: Effort | None,
) -> str:
    payload = {
        "model": model,
        "messages": [m.model_dump() for m in messages],
        "schema": schema.model_json_schema() if schema else None,
        "max_tokens": max_tokens,
        "effort": effort,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _estimate_input_tokens(messages: Sequence[Message], schema: type[BaseModel] | None) -> int:
    # shortcut: ~3 chars/token heuristic can undercount dense code; switch to the
    # count_tokens endpoint if the ledger shows real input above the estimate.
    chars = sum(len(m.content) for m in messages)
    if schema is not None:
        chars += len(json.dumps(schema.model_json_schema()))
    return chars // 3 + 16 * len(messages) + 64


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LLMError(f"{path} must be a YAML mapping")
    return data
