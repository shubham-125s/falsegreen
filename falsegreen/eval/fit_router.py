"""Choose the cascade's thresholds on dev, by the pre-registered rules (M6).

Run: `uv run python -m falsegreen.eval.fit_router config/router_fit_all.yaml`. Reads the eval runs
of B1, `stages12` and the variant of escalated pairs (`escalated`, or M6's key `stages12_judge`);
writes runs/<id>/outputs/router.yaml, naming that variant, to be copied to config/router.yaml.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from falsegreen.eval import metrics as m
from falsegreen.eval.compare import load_run
from falsegreen.runs import git_sha, new_run, write_summary


def escalate_at(first: Sequence[float], usd: Sequence[float], max_mean_usd: float) -> float:
    """The lowest threshold on the stage 1-2 score that keeps the mean cost within the limit.
    `usd` is what the judge costs for each pair. inf: nothing can be escalated."""
    best = math.inf
    for t in sorted(set(first), reverse=True):
        if sum(u for p, u in zip(first, usd, strict=True) if p >= t) / len(first) > max_mean_usd:
            break
        best = t
    return best


def cascade_scores(
    first: Sequence[float], full: Sequence[float], usd: Sequence[float], at: float
) -> tuple[list[float], list[float]]:
    """(score, dollars) per pair for a given escalation threshold."""
    up = [p >= at for p in first]
    scores = [b if e else a for a, b, e in zip(first, full, up, strict=True)]
    return scores, [u if e else 0.0 for u, e in zip(usd, up, strict=True)]


def verdict_thresholds(
    y: Sequence[int], s: Sequence[float], max_false_alarm: float, max_missed: float
) -> tuple[float, float]:
    """(t_trust, t_reject), see "Verdict mapping" in the pre-registration."""
    t_reject = m.at_false_alarm(y, s, max_false_alarm).threshold
    wrong = sorted(p for p, label in zip(s, y, strict=True) if label)
    if not wrong:
        raise ValueError("no wrong patch to set t_trust on")
    return min(wrong[math.floor(max_missed * len(wrong) + 1e-9)], t_reject), t_reject


def escalated_eval(cfg: dict[str, Any]) -> tuple[Path, str]:
    """The eval run of the escalated pairs' variant, and that variant, as its run recorded it.
    `escalated` since the refit; M6's config named the run under `stages12_judge`."""
    run = Path(cfg.get("escalated") or cfg["stages12_judge"])
    verifier: str = yaml.safe_load((run / "config.yaml").read_text("utf-8"))["verifier"]
    return run, verifier


def main(config_path: Path) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    commit = git_sha()
    keys, _, b1_usd = load_run(Path(cfg["b1"]))
    keys1, first, _ = load_run(Path(cfg["stages12"]))
    full_run, variant = escalated_eval(cfg)
    keys2, full, usd = load_run(full_run)
    if not keys == keys1 == keys2:
        raise ValueError("the eval runs do not score the same labelled pairs")
    y = [k[2] for k in keys]
    limit = cfg["max_cost_share_of_b1"] * m.per_verdict(b1_usd)
    at = escalate_at(first, usd, limit)
    s, spent = cascade_scores(first, full, usd, at)
    t_trust, t_reject = verdict_thresholds(y, s, cfg["max_false_alarm"], cfg["max_missed"])
    run_dir = new_run(cfg, cfg["seed"])
    router = {
        "escalate_at": at,
        "t_trust": t_trust,
        "t_reject": t_reject,
        "commit": commit,
        "run": run_dir.as_posix(),
        "combiner_run": cfg["combiner_run"],
        "escalated": variant,
    }
    (run_dir / "outputs" / "router.yaml").write_text(yaml.safe_dump(router), "utf-8")
    write_summary(run_dir, {
        **router,
        "pairs": len(y),
        "escalated_pairs": sum(p >= at for p in first),  # runs before D-054 call it "escalated"
        "usd_per_verdict": m.per_verdict(spent),
        "b1_usd_per_verdict": m.per_verdict(b1_usd),
    })  # fmt: skip
    print(run_dir)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
