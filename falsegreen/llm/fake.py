from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Sequence

from pydantic import BaseModel

from falsegreen.llm.gateway import DEFAULT_MAX_TOKENS, Completion, Effort, LLMError, Message


class FakeCall(BaseModel):
    messages: list[Message]
    model: str
    schema_name: str | None
    instance_id: str | None


class FakeLLM:
    """Scripted stand-in for Gateway: returns replies in order, costs $0, no network or files."""

    def __init__(self, replies: Iterable[str]) -> None:
        self._replies = deque(replies)
        self.calls: list[FakeCall] = []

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
        if not self._replies:
            raise LLMError("FakeLLM: no scripted replies left")
        self.calls.append(
            FakeCall(
                messages=list(messages),
                model=model,
                schema_name=schema.__name__ if schema else None,
                instance_id=instance_id,
            )
        )
        text = self._replies.popleft()
        return Completion(
            text=text,
            parsed=schema.model_validate_json(text) if schema else None,
            model=model,
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            cached=False,
            stop_reason="end_turn",
        )
