"""Verifier interface, registry, the B0 baseline and the stage 1-2 verifiers.

A verifier sees one `Pair`: the instance (verifier-visible fields only, hard rule 1) and one
candidate patch. Labels and gold data never reach it; the eval runner joins labels only
after every prediction is made.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field

from falsegreen.data.models import Candidate, Instance
from falsegreen.eval.peers import PeerPool
from falsegreen.llm.gateway import Gateway, LedgerEntry
from falsegreen.llm.routing import RoutingProvider
from falsegreen.sandbox.cache import CachedSandbox
from falsegreen.sandbox.docker import DockerSandbox
from falsegreen.stages.base import Stage, StageContext, StageResult
from falsegreen.stages.combine import CrossFit
from falsegreen.stages.diff import SIGNALS, DiffStage
from falsegreen.stages.judge import JudgeStage
from falsegreen.stages.probes import ProbeWriter
from falsegreen.stages.static import StaticStage
from falsegreen.stages.suite import SuiteStage, suite_executed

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
    replayed_dollars: float = Field(default=0.0, ge=0.0)  # same, for cached model replies
    no_evidence: bool = False  # scored by the pre-registered rule, see `Gaps`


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


def run_in_order(
    stages: Sequence[Stage], pair: Pair, context: StageContext
) -> dict[str, StageResult]:
    """Every stage sees the evidence of the ones before it."""
    got: dict[str, StageResult] = {}
    for s in stages:
        got[s.name] = r = s.run(pair.instance, pair.candidate, context)
        lines = tuple(f"{s.name}: {line}" for line in r.evidence)
        context = replace(context, evidence=context.evidence + lines)
    return got


def _executed(context: StageContext) -> float:
    """Container seconds run (not replayed) so far; the eval runner's clock has these."""
    seconds: list[float] = getattr(context.sandbox, "run_seconds", [])
    return sum(seconds)


class Gaps(BaseModel):
    """Pairs for which a stage gave no evidence, also after one rerun. They are scored with the
    share of wrong pairs in dev and the verdict `review` (pre-registration, 2026-12-16)."""

    model_config = ConfigDict(frozen=True)
    share_wrong: float = 0.0
    pairs: frozenset[tuple[str, str]] = frozenset()  # (instance_id, submitter)

    def __contains__(self, pair: Pair) -> bool:
        return (pair.instance.instance_id, pair.candidate.submitter) in self.pairs

    def prediction(self, pair: Pair) -> Prediction:
        return Prediction(
            instance_id=pair.instance.instance_id,
            submitter=pair.candidate.submitter,
            p_wrong=self.share_wrong,
            verdict="review",
            no_evidence=True,
        )


NO_GAPS = Gaps()


# Failures that say nothing about the pair: the pre-registered rule needs one rerun first.
PASSING = ("Throttling", "ConnectionClosed", "EndpointConnection", "Expired")


def pairs_without_evidence(
    stage_runs: Iterable[Path], recorded: Iterable[Path] = ()
) -> frozenset[tuple[str, str]]:
    """The pairs these runs recorded without a result. Scoring stops on any other missing
    result, so a run that was forgotten, stopped by the budget or not rerun cannot pass as a gap.
    `NoCredentials` stays a gap: machines without model access record it for a missing reply.
    `recorded`: committed runs that a stage run replays at max_usd 0. A call the replay could not
    send is a gap only where one of them already records the pair without a result."""
    before = pairs_without_evidence(recorded) if recorded else frozenset()
    out = set()
    for run in stage_runs:
        for line in (run / "outputs" / "stages.jsonl").read_text("utf-8").splitlines():
            r = json.loads(line)
            if r["stages"] is None:
                key = (r["instance_id"], r["submitter"])
                if "call not sent" in r["reason"] and key not in before:  # BudgetExceeded
                    raise ValueError(f"{run}: a model call was never sent; finish the run first")
                if any(p in r["reason"] for p in PASSING):
                    raise ValueError(f"{run}: {r['instance_id']} failed in passing; rerun first")
                out.add(key)
    return frozenset(out)


def load_gaps(cfg: dict[str, Any], stages: Iterable[str]) -> Gaps:
    """`cfg` is config/verifier_stages.yaml; `stages` are keys of its `evidence_runs`."""
    dev = json.loads((Path(cfg["combiner_run"]) / "summary.json").read_text("utf-8"))
    replayed = cfg.get("replayed_runs", {})  # stage -> the committed runs its evidence run replays
    pairs: frozenset[tuple[str, str]] = frozenset()
    for s in stages:  # per stage: a gap recorded for one stage never excuses another
        recorded = [Path(r) for r in replayed.get(s, [])]
        pairs |= pairs_without_evidence([Path(cfg["evidence_runs"][s])], recorded)
    return Gaps(share_wrong=dev["wrong"] / dev["pairs"], pairs=pairs)


class StagesVerifier:
    """Runs the stages and turns their features into P(wrong).

    An instance the combiner was trained on is scored by the fold model that left it out. The
    verdict is always `review`: only the cascade has thresholds (config/router.yaml)."""

    def __init__(
        self,
        name: str,
        stages: Sequence[Stage],
        context: StageContext,
        combiner: CrossFit,
        gaps: Gaps = NO_GAPS,
    ) -> None:
        self.name, self.stages, self.context, self.combiner = name, stages, context, combiner
        self.gaps = gaps

    def predict(self, pair: Pair) -> Prediction:
        if pair in self.gaps:
            return self.gaps.prediction(pair)
        before = _executed(self.context)
        got = run_in_order(self.stages, pair, self.context)
        executed = _executed(self.context) - before
        x = {f"{n}.{f}": v for n, r in got.items() for f, v in r.features.items()}
        return Prediction(
            instance_id=pair.instance.instance_id,
            submitter=pair.candidate.submitter,
            p_wrong=self.combiner.model_for(pair.instance.instance_id).prob(x),
            verdict="review",
            replayed_seconds=max(0.0, sum(r.seconds for r in got.values()) - executed),
            replayed_dollars=sum(r.replayed_usd for r in got.values()),
        )


class JudgeVerifier:
    """The judge's P(wrong) as stated, without a combiner. B1: the judge is the only stage.
    Stage 5 alone: stages 1-2 run before it and only supply its evidence."""

    def __init__(
        self, name: str, stages: Sequence[Stage], context: StageContext, gaps: Gaps = NO_GAPS
    ) -> None:
        self.name, self.stages, self.context, self.gaps = name, stages, context, gaps

    def predict(self, pair: Pair) -> Prediction:
        if pair in self.gaps:
            return self.gaps.prediction(pair)
        before = _executed(self.context)
        got = run_in_order(self.stages, pair, self.context)
        executed = _executed(self.context) - before
        return Prediction(
            instance_id=pair.instance.instance_id,
            submitter=pair.candidate.submitter,
            p_wrong=got["judge"].score,
            verdict="review",
            replayed_seconds=max(0.0, sum(r.seconds for r in got.values()) - executed),
            replayed_dollars=got["judge"].replayed_usd,
        )


class Router(BaseModel):
    """The frozen thresholds of config/router.yaml, written by falsegreen.eval.fit_router."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    escalate_at: float
    t_trust: float
    t_reject: float
    commit: str
    run: str
    combiner_run: str  # the models whose scores the thresholds were fitted on
    escalated: str = "stages12_judge"  # the variant of escalated pairs; M6's has no such field

    def verdict(self, p: float) -> Verdict:
        if p >= self.t_reject:
            return "reject"
        return "trust" if p < self.t_trust else "review"


class Cascade:
    """Stages 1-2 for every pair; the judge only for pairs they find suspicious enough."""

    name = "cascade"

    def __init__(self, cheap: Verifier, full: Verifier, router: Router) -> None:
        self.cheap, self.full, self.router = cheap, full, router

    def predict(self, pair: Pair) -> Prediction:
        first = got = self.cheap.predict(pair)
        if first.no_evidence:
            return first
        if first.p_wrong >= self.router.escalate_at:
            # `full` replays stages 1-2 from the cache; their time is already counted in `first`
            got = self.full.predict(pair).model_copy(
                update={"replayed_seconds": first.replayed_seconds}
            )
            if got.no_evidence:
                return got
        return got.model_copy(update={"verdict": self.router.verdict(got.p_wrong)})


def suite_stage(cfg: dict[str, Any], evidence_limit: int = 20) -> SuiteStage:
    return SuiteStage(
        cfg["timeout_s"],
        cfg["file_timeout_s"],
        cfg["jobs"],
        cfg["base_runs"],
        cfg["retry_timeout_s"],
        evidence_limit,
    )


def capped_gateway(run_id: str, max_usd: float | None) -> Gateway:
    """`max_usd` can lower the run limit of config/budget.yaml, never raise it."""
    gateway = Gateway.from_config(run_id, provider=RoutingProvider())
    if max_usd is not None:
        limit = min(max_usd, gateway.budget.per_run_usd)
        gateway.budget = gateway.budget.model_copy(update={"per_run_usd": limit})
    return gateway


def run_cost(run_id: str, ledger: Path = Path("runs/ledger.jsonl")) -> dict[str, float]:
    """Dollars of one run, in total and per instance, from the ledger."""
    out = {"total": 0.0}
    for line in ledger.read_text("utf-8").splitlines():
        e = LedgerEntry.model_validate_json(line)
        if e.run_id == run_id:
            for key in ("total", e.instance_id or "no instance"):
                out[key] = out.get(key, 0.0) + e.cost_usd
    return {k: round(v, 4) for k, v in sorted(out.items())}


def probe_writer(cfg: dict[str, Any], run_id: str) -> ProbeWriter:
    d = cfg["diff"]
    return ProbeWriter(
        capped_gateway(run_id, d.get("max_usd")),
        d["model"],
        max_probes=d["max_probes"],
        max_tokens=d["max_tokens"],
        effort=d["effort"],
        max_chars=d["max_chars"],
    )


def diff_stage(cfg: dict[str, Any], run_id: str, signals: Sequence[str] = SIGNALS) -> DiffStage:
    d = cfg["diff"]
    writer = probe_writer(cfg, run_id)
    # Configs without `peer_draws` (M5, M6) keep their rule: no spare for a voter that fails.
    pool = PeerPool(Path(cfg["experiments"]), d.get("peer_draws", d["peers"]), cfg["seed"])
    return DiffStage(
        writer,
        lambda i, c: pool.peers(i.instance_id, c),
        signals,
        d["probe_timeout_s"],
        d["peers"],
        d.get("ignore_base_votes", False),  # configs of M5 and M6 keep the old rule
    )


def judge_stage(cfg: dict[str, Any], run_id: str, max_usd: float | None = None) -> JudgeStage:
    j = cfg["judge"]
    return JudgeStage(
        capped_gateway(run_id, j["max_usd"] if max_usd is None else max_usd),
        j["model"],
        max_tokens=j["max_tokens"],
        effort=j["effort"],
        max_chars=j["max_chars"],
        with_evidence=bool(cfg.get("evidence_from")),
    )


def cached_docker(cfg: dict[str, Any]) -> CachedSandbox:
    docker = DockerSandbox.from_config(cfg)
    return CachedSandbox(docker, Path(cfg["cache"]), docker.version, suite_executed)


def split_signals(entries: Sequence[str]) -> tuple[list[str], list[str]]:
    """A variant's entries as (stages 1-2, signals of stage 3). "diff" means all signals."""
    stages = [e for e in entries if not e.startswith("diff")]
    if "diff" in entries:
        return stages, list(SIGNALS)
    return stages, [e.removeprefix("diff.") for e in entries if e.startswith("diff.")]


def with_evidence(stages: Sequence[str], judge_cfg: dict[str, Any]) -> list[str]:
    """Stage 5's judge sees the evidence of stages 1-2, so they run first, even for a model
    that reads the judge's features only (`judge_cal`, pre-registration, 2026-12-16)."""
    if "judge" not in stages or not judge_cfg.get("evidence_from"):
        return list(stages)
    return [s for s in ("static", "suite") if s not in stages] + list(stages)


def stages_verifier(
    name: str, config: Path = Path("config/verifier_stages.yaml")
) -> StagesVerifier:
    """`name` is a variant in the combiner run named by the config."""
    cfg = yaml.safe_load(config.read_text("utf-8"))
    run_cfg = yaml.safe_load(Path(cfg["stages"]).read_text("utf-8"))
    models = json.loads((Path(cfg["combiner_run"]) / "outputs" / "models.json").read_text("utf-8"))
    available: dict[str, Stage] = {"static": StaticStage(), "suite": suite_stage(run_cfg)}
    stages, signals = split_signals(cfg["variants"][name])
    if "judge" in stages:  # max_usd 0: scoring replays saved replies and never pays for new ones
        judge_cfg = yaml.safe_load(Path(cfg["judge"]).read_text("utf-8"))
        available["judge"] = judge_stage(judge_cfg, f"eval-{name}", max_usd=0)
        stages = with_evidence(stages, judge_cfg)
    used = [available[s] for s in stages]
    if signals:
        diff_cfg = yaml.safe_load(Path(cfg["diff"]).read_text("utf-8"))
        diff_cfg["diff"]["max_usd"] = 0  # scoring replays saved replies and never pays for new ones
        used.append(diff_stage(diff_cfg, f"eval-{name}", signals))
    return StagesVerifier(
        name,
        used,
        StageContext(sandbox=cached_docker(run_cfg)),
        CrossFit.model_validate(models[name]),
        load_gaps(cfg, [*stages, *(["diff"] if signals else [])]),
    )


def b1(config: Path = Path("config/verifier_stages.yaml")) -> Verifier:
    cfg = yaml.safe_load(config.read_text("utf-8"))
    judge = judge_stage(yaml.safe_load(Path(cfg["b1"]).read_text("utf-8")), "eval-b1", max_usd=0)
    return JudgeVerifier("b1", [judge], StageContext(), load_gaps(cfg, ["b1"]))


def stage5(config: Path = Path("config/verifier_stages.yaml")) -> Verifier:
    v = stages_verifier("stages12_judge", config)
    return JudgeVerifier("stage5", v.stages, v.context, v.gaps)


def load_router(
    path: Path = Path("config/router.yaml"), models: Path = Path("config/verifier_stages.yaml")
) -> Router:
    router = Router.model_validate(yaml.safe_load(path.read_text("utf-8")))
    cfg = yaml.safe_load(models.read_text("utf-8"))
    used = cfg["combiner_run"]
    if router.combiner_run != used:
        raise ValueError(f"{path} was fitted on {router.combiner_run}, but the models are {used}")
    escalated = cfg.get("escalated", "stages12_judge")
    if router.escalated != escalated:
        raise ValueError(
            f"{path} was fitted for {router.escalated}, but {models} escalates to {escalated}"
        )
    return router


def cascade(config: Path = Path("config/verifier_stages.yaml")) -> Verifier:
    router = load_router(models=config)
    # M6 escalated to `stages12_judge`; the refit to `judge_cal` (pre-registration, 2026-12-16)
    escalated = yaml.safe_load(config.read_text("utf-8")).get("escalated", "stages12_judge")
    return Cascade(stages_verifier("stages12", config), stages_verifier(escalated, config), router)


REGISTRY: dict[str, Callable[[], Verifier]] = {
    "b0": B0,
    "b1": b1,
    "cascade": cascade,
    "stage5": stage5,
    **{
        name: partial(stages_verifier, name)
        for name in (
            "stages12",
            "stage1",
            "stage2",
            "stages123",
            "stages12_change",
            "stages12_consensus",
            "stages12_issue",
            "stage3",
            "stages12_judge",
            "judge_cal",
        )
    },
}
