"""Any Bedrock model through the Converse API. Used only through the gateway (hard rule 4).

`global.` and `us.` are AWS inference profiles: AWS picks the region, the model stays the same.
Credentials come from AWS: a role or a login."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Any

import anthropic
from pydantic import BaseModel

from falsegreen.llm.gateway import Effort, LLMError, Message, ProviderReply


def _client() -> Any:
    import boto3
    from botocore.config import Config

    # Only refused requests are retried by hand (rerun); a timeout may already have been billed.
    config = Config(read_timeout=300, retries={"total_max_attempts": 1})
    return boto3.client(
        "bedrock-runtime", region_name=os.environ.get("AWS_REGION") or "us-east-1", config=config
    )


class BedrockProvider:
    def __init__(self, client: Any = None) -> None:
        self._client = client or _client()

    def send(
        self,
        *,
        model: str,
        messages: Sequence[Message],
        max_tokens: int,
        effort: Effort | None,
        schema: type[BaseModel] | None,
    ) -> ProviderReply:
        kw: dict[str, Any] = {
            "modelId": model,
            "system": [{"text": m.content} for m in messages if m.role == "system"],
            "messages": [
                {"role": m.role, "content": [{"text": m.content}]}
                for m in messages
                if m.role != "system"
            ],
            "inferenceConfig": {"maxTokens": max_tokens},
        }
        if effort:
            kw["additionalModelRequestFields"] = {"reasoning_effort": effort}
        if schema:
            text = json.dumps(anthropic.transform_schema(schema))
            kw["outputConfig"] = {
                "textFormat": {
                    "type": "json_schema",
                    "structure": {"jsonSchema": {"name": schema.__name__, "schema": text}},
                }
            }
        try:
            got = self._client.converse(**kw)
        except Exception as e:  # botocore builds its exception types at run time
            raise LLMError(f"Bedrock call failed: {type(e).__name__}: {str(e)[:300]}") from e
        # `inputTokens` leaves out what went through the vendor's prompt cache. All of
        # it is counted at the full price, which can overstate the cost but never hide it.
        parts = ("inputTokens", "cacheReadInputTokens", "cacheWriteInputTokens")
        prompt_tokens = sum(got["usage"].get(k) or 0 for k in parts)
        return ProviderReply(
            text="".join(b.get("text", "") for b in got["output"]["message"]["content"]),
            model=model,
            input_tokens=prompt_tokens,
            output_tokens=got["usage"]["outputTokens"],
            stop_reason=got["stopReason"],
        )
