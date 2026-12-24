"""The common stage interface (M4).

A stage sees the instance (verifier-visible fields only), one candidate patch and a context.
Nothing here or in any stage may import gold data or label code (hard rule 1);
tests/test_stages_no_gold.py enforces it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from falsegreen.data.models import Candidate, Instance
from falsegreen.sandbox.docker import Sandbox


class StageError(RuntimeError):
    """The stage has no evidence (infrastructure failure). Never read as a verdict."""


@dataclass(frozen=True)
class StageContext:
    sandbox: Sandbox | None = None  # execution stages only
    evidence: tuple[str, ...] = ()  # of the stages before this one, as "stage: line"


class StageResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    score: float = Field(ge=0.0, le=1.0)  # stand-alone suspicion; the combiner uses `features`
    features: dict[str, float]
    seconds: float = Field(ge=0.0)  # container time, as first measured (also when cached)
    evidence: list[str]
    usd: float = Field(default=0.0, ge=0.0)  # model cost, as first paid (also when cached)
    replayed_usd: float = Field(default=0.0, ge=0.0)  # the part of `usd` not spent in this run


class Stage(Protocol):
    name: str

    def run(
        self, instance: Instance, candidate: Candidate, context: StageContext
    ) -> StageResult: ...
