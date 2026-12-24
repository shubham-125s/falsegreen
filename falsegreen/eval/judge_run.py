"""Pay for the judge's replies: B1 or stage 5, one call per pair (M6).

Run: `uv run python -m falsegreen.eval.judge_run config/judge_b1.yaml`. Writes one line per pair to
runs/<id>/outputs/stages.jsonl, in the format of stage_run, so the combiner can read it. Replies
stay in the gateway cache; a rerun pays only for calls that failed. Labels are not used.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml

from falsegreen.eval.run import dev_pair_loader, pair_rows
from falsegreen.eval.stage_run import select_rows
from falsegreen.eval.verifiers import (
    Pair,
    cached_docker,
    judge_stage,
    run_cost,
    run_in_order,
    suite_stage,
)
from falsegreen.llm.gateway import LLMError
from falsegreen.runs import new_run, write_summary
from falsegreen.stages.base import Stage, StageContext, StageError
from falsegreen.stages.judge import PROMPT_VERSION
from falsegreen.stages.static import StaticStage


def judge_all(
    pairs: Sequence[Pair], stages: Sequence[Stage], context: StageContext, out: Path
) -> dict[str, int]:
    """The last stage is the judge; only its result is written."""
    counts = {"ok": 0, "failed": 0}
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for pair in pairs:
            row: dict[str, object] = {
                "instance_id": pair.instance.instance_id,
                "repo": pair.instance.repo,
                "submitter": pair.candidate.submitter,
                "stages": None,
                "reason": "",
            }
            try:
                got = run_in_order(stages, pair, context)["judge"]
                row["stages"] = {"judge": got.model_dump()}
                counts["ok"] += 1
            except (LLMError, StageError) as e:
                row["reason"] = str(e)[:500]
                counts["failed"] += 1
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            print(row["instance_id"], row["submitter"], row["reason"] or "ok", flush=True)
    return counts


def main(config_path: Path) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    rows = select_rows(pair_rows(Path(cfg["labels"])), cfg.get("instances"))
    load = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    pairs = [load(r.instance_id, r.repo, r.submitter) for r in rows]
    run_dir = new_run({**cfg, "prompt_version": PROMPT_VERSION}, cfg["seed"])
    stages: list[Stage] = [judge_stage(cfg, run_dir.name)]
    context = StageContext()
    if cfg.get("evidence_from"):  # stages 1-2 replay from the container cache
        stage_cfg = yaml.safe_load(Path(cfg["evidence_from"]).read_text("utf-8"))
        stages = [StaticStage(), suite_stage(stage_cfg), *stages]
        context = StageContext(sandbox=cached_docker(stage_cfg))
    counts = judge_all(pairs, stages, context, run_dir / "outputs" / "stages.jsonl")
    spent = run_cost(run_dir.name)["total"]
    summary = {"pairs": len(pairs), "calls": counts, "usd": spent, "prompt": PROMPT_VERSION}
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary))
    if counts["failed"]:
        raise SystemExit(f"{counts['failed']} calls failed; rerun, finished calls are cached")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
