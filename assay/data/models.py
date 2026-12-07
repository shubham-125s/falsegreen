"""Typed records. `Instance` is what the verifier may see; `Gold` is for labels and scoring only."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Instance(BaseModel):
    """Verifier-visible fields (hard rule 1). hints_text is excluded: it is not issue text."""

    model_config = ConfigDict(frozen=True)
    instance_id: str
    repo: str
    base_commit: str
    version: str
    problem_statement: str


class Gold(BaseModel):
    """Gold patch, gold tests and harness spec. Never pass to a verifier stage."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)
    instance_id: str
    patch: str
    test_patch: str
    fail_to_pass: list[str] = Field(alias="FAIL_TO_PASS")
    pass_to_pass: list[str] = Field(alias="PASS_TO_PASS")
    image: str
    eval_script: str


class Candidate(BaseModel):
    model_config = ConfigDict(frozen=True)
    instance_id: str
    submitter: str
    patch: str


class Outcome(BaseModel):
    """Official leaderboard result for one candidate."""

    model_config = ConfigDict(frozen=True)
    instance_id: str
    submitter: str
    resolved: bool
