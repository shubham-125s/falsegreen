"""Verifier interface, registry and the B0 baseline.

A verifier sees one `Pair`: the instance (verifier-visible fields only, hard rule 1) and one
candidate patch. Labels and gold data never reach it; the eval runner joins labels only
after every prediction is made.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from assay.data.models import Candidate, Instance

Verdict = Literal["trust", "review", "reject"]


class Pair(BaseModel):
    model_config = ConfigDict(frozen=True)
    instance: Instance
    candidate: Candidate


class Prediction(BaseModel):
    model_config = ConfigDict(frozen=True)
    instance_id: str
    submitter: str
    p_wrong: float = Field(ge=0.0, le=1.0)
    verdict: Verdict
    # Original container time of results served from the cache. Dollars and wall-clock time are
    # measured by the eval runner, never reported by the verifier (pre-registration, Cost).
    replayed_seconds: float = Field(default=0.0, ge=0.0)


class Verifier(Protocol):
    name: str

    def predict(self, pair: Pair) -> Prediction: ...


class B0:
    """The tests-pass baseline: every plausible patch already passed its tests, so trust it.

    It adds no work beyond the official test run every candidate already had, so its cost
    and time are 0."""

    name = "b0"

    def predict(self, pair: Pair) -> Prediction:
        return Prediction(
            instance_id=pair.instance.instance_id,
            submitter=pair.candidate.submitter,
            p_wrong=0.0,
            verdict="trust",
        )


REGISTRY: dict[str, Callable[[], Verifier]] = {"b0": B0}
