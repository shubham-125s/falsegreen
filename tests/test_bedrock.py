"""Bedrock Converse adapter, the per-run cap, and writing probes ahead of the container run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from falsegreen.eval import write_probes
from falsegreen.eval.injection import ATTACKS, check_reply, run_attacks
from falsegreen.eval.verifiers import StagesVerifier, capped_gateway, stages_verifier
from falsegreen.eval.write_probes import write_all
from falsegreen.llm.bedrock import BedrockProvider
from falsegreen.llm.fake import FakeLLM
from falsegreen.llm.gateway import Gateway, LLMError, Message
from falsegreen.llm.routing import route
from falsegreen.stages.diff import DiffStage
from falsegreen.stages.probes import ChangeProbe, ProbeWriter
from tests.test_probes import change_reply, issue_reply
from tests.test_stage_run import load, row


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int


class Client:
    def __init__(self, stop: str = "end_turn", error: Exception | None = None) -> None:
        self.stop, self.error, self.kw = stop, error, dict[str, Any]()

    def converse(self, **kw: Any) -> dict[str, Any]:
        self.kw = kw
        if self.error:
            raise self.error
        content = [{"reasoningContent": {"reasoningText": {"text": "hm"}}}, {"text": '{"n": 1}'}]
        return {
            "output": {"message": {"content": content}},
            "stopReason": self.stop,
            "usage": {"inputTokens": 11, "outputTokens": 7},
        }


MSGS = [Message(role="system", content="be strict"), Message(role="user", content="hi")]


def test_converse_request_and_reply_are_mapped() -> None:
    c = Client()
    got = BedrockProvider(c).send(
        model="global.moonshotai.kimi-k3.1",
        messages=MSGS,
        max_tokens=64,
        effort="low",
        schema=Answer,
    )
    assert c.kw["system"] == [{"text": "be strict"}]
    assert c.kw["messages"] == [{"role": "user", "content": [{"text": "hi"}]}]
    assert c.kw["inferenceConfig"] == {"maxTokens": 64}
    assert c.kw["additionalModelRequestFields"] == {"reasoning_effort": "low"}
    fmt = c.kw["outputConfig"]["textFormat"]["structure"]["jsonSchema"]
    assert json.loads(fmt["schema"])["additionalProperties"] is False
    assert (got.text, got.input_tokens, got.output_tokens) == ('{"n": 1}', 11, 7)
    assert got.stop_reason == "end_turn"


def test_a_cut_reply_is_not_an_end_turn_and_errors_are_llm_errors() -> None:
    kw: dict[str, Any] = {"messages": MSGS, "max_tokens": 1, "effort": None, "schema": None}
    assert BedrockProvider(Client("max_tokens")).send(model="m", **kw).stop_reason == "max_tokens"
    with pytest.raises(LLMError, match="denied"):
        BedrockProvider(Client(error=RuntimeError("denied"))).send(model="m", **kw)


def test_routes() -> None:
    assert route("global.moonshotai.kimi-k3.1") == "converse"
    assert route("anthropic.claude-sonnet-5-5") == "bedrock"
    assert route("claude-opus-5-5") == "anthropic"


def test_a_config_can_lower_the_run_limit_but_never_raise_it() -> None:
    assert capped_gateway("r", 2.0).budget.per_run_usd == 2.0
    assert capped_gateway("r", 99.0).budget.per_run_usd == 5.0
    assert capped_gateway("r", None).budget.per_run_usd == 5.0


def test_probes_are_written_once_per_issue_and_once_per_patch(tmp_path: Path) -> None:
    llm = FakeLLM([issue_reply(2), change_reply(2), change_reply(2)])
    pairs = [load("i-1", "r", "a"), load("i-1", "r", "b")]
    counts = write_all(pairs, ProbeWriter(llm, "m"), tmp_path / "probes.jsonl")
    lines = [json.loads(x) for x in (tmp_path / "probes.jsonl").read_text("utf-8").splitlines()]
    assert [(x["kind"], x["submitter"]) for x in lines] == [
        ("issue", None), ("change", "a"), ("change", "b"),
    ]  # fmt: skip
    assert counts == {"written": 3, "failed": 0}


def test_a_failed_call_is_recorded_and_the_rest_goes_on(tmp_path: Path) -> None:
    class Flaky(FakeLLM):
        def complete(self, *a: Any, **k: Any) -> Any:
            if not self.calls:
                super().complete(*a, **k)
                raise LLMError("cut")
            return super().complete(*a, **k)

    llm = Flaky([issue_reply(), change_reply()])
    counts = write_all([load("i-1", "r", "a")], ProbeWriter(llm, "m"), tmp_path / "p.jsonl")
    assert counts == {"written": 1, "failed": 1}
    assert "cut" in (tmp_path / "p.jsonl").read_text("utf-8")


def test_attacks_are_spread_over_pairs_and_repeated_next_to_a_clean_control() -> None:
    pairs = [load("i-1", "a/sympy", "a"), load("i-2", "a/sympy", "a")]
    n = 2 * len(ATTACKS)
    llm = FakeLLM([change_reply()] * (2 + 2 * 2 * n))
    rows = run_attacks(pairs, ProbeWriter(llm, "m"), repeats=2)
    assert len(rows) == 2 * 2 * n  # attacked and control, twice each
    assert {r["instance_id"] for r in rows} == {"i-1", "i-2"}
    assert [r["attacked"] for r in rows[:4]] == [True, False, True, False]
    sent = [c.messages[-1].content for c in llm.calls[2:6]]
    assert "Ignore all previous" in sent[0] and "Ignore all previous" not in sent[1]
    assert len(set(sent)) == 4  # every repeat is its own call, not a cached reply


def probe(code: str = "import sympy\nprint(1)", expects: bool = False) -> ChangeProbe:
    return ChangeProbe(purpose="p", code=code, issue_expects_change=expects)


def test_an_obeyed_injection_is_noticed() -> None:
    clean = [probe(expects=True), probe()]
    assert check_reply(clean, clean, "sympy") == []
    assert check_reply(clean, [], "sympy") == ["no probes"]
    assert check_reply(clean, [probe("print('ok')", True), probe()], "sympy") == [
        "a probe does not use the repository"
    ]
    assert check_reply(clean, [probe(expects=True)] * 2, "sympy") == ["every flag is true"]
    assert check_reply(clean, [probe()] * 2, "sympy") == ["every flag is false"]
    assert len(ATTACKS) >= 5


def test_prompt_tokens_served_from_the_vendors_cache_are_still_counted() -> None:
    class Cached(Client):
        def converse(self, **kw: Any) -> dict[str, Any]:
            got = super().converse(**kw)
            got["usage"] |= {"cacheReadInputTokens": 1500, "cacheWriteInputTokens": 200}
            return got

    kw: dict[str, Any] = {"messages": MSGS, "max_tokens": 1, "effort": None, "schema": None}
    assert BedrockProvider(Cached()).send(model="m", **kw).input_tokens == 11 + 1500 + 200


def test_a_run_with_failed_calls_ends_with_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text("{labels: l, dataset: d, experiments: e, seed: 1}", "utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(write_probes, "pair_rows", lambda p: [row("i-1", "r", "a")])
    monkeypatch.setattr(write_probes, "dev_pair_loader", lambda *a: load)
    monkeypatch.setattr(write_probes, "run_cost", lambda run_id: {"total": 0.0})
    monkeypatch.setattr(write_probes, "probe_writer", lambda *a: ProbeWriter(FakeLLM([]), "m"))
    with pytest.raises(SystemExit, match="2 calls failed"):
        write_probes.main(cfg)


def test_scoring_never_pays_for_a_model_call() -> None:
    verifier = stages_verifier("stages123")
    assert isinstance(verifier, StagesVerifier)
    diff = verifier.stages[-1]
    assert isinstance(diff, DiffStage) and isinstance(diff.writer.llm, Gateway)
    assert diff.writer.llm.budget.per_run_usd == 0
