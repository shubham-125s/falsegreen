"""How much dev scores depend on the fold seed, and on leaving instances out of the fit.

Run: `uv run python -m falsegreen.eval.fold_seeds config/fold_seeds.yaml`. For each seed, one
variant is cross-fitted on all labelled pairs and again without the named instances (pairs without
evidence in another stage run); both are scored out of fold on the pairs they share. A check on
dev, written after its first look (D-051): nothing is chosen from it.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from falsegreen.eval import metrics as m
from falsegreen.eval.fit_combiner import cross_fit, load_features, select_features
from falsegreen.eval.run import labelled_rows
from falsegreen.runs import new_run, write_summary
from falsegreen.stages.combine import Features


def spread(
    rows: Sequence[Features],
    y: Sequence[int],
    groups: Sequence[str],
    names: Sequence[str],
    grid: Sequence[float],
    k: int,
    seeds: Sequence[int],
    left_out: Sequence[str],
    log_counts: Sequence[str],
) -> list[dict[str, Any]]:
    keep = [i for i, g in enumerate(groups) if g not in left_out]

    def oof(idx: Sequence[int], seed: int) -> tuple[dict[int, float], float]:
        x, yy, gg = [rows[i] for i in idx], [y[i] for i in idx], [groups[i] for i in idx]
        cf = cross_fit(x, yy, gg, names, grid, k, seed, log_counts)
        return {i: cf.model_for(groups[i]).prob(rows[i]) for i in idx}, cf.final.l2

    out = []
    for seed in seeds:
        everything, l2_all = oof(range(len(rows)), seed)
        without, l2_without = oof(keep, seed)
        labels = [y[i] for i in keep]
        out.append({
            "seed": seed,
            "pairs_all": len(rows),
            "pairs_without": len(keep),
            "pr_auc_all": m.average_precision(labels, [everything[i] for i in keep]),
            "pr_auc_without": m.average_precision(labels, [without[i] for i in keep]),
            "l2_all": l2_all,
            "l2_without": l2_without,
        })  # fmt: skip
    return out


def main(config_path: Path) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    features = load_features(Path(cfg["stage_run"]))
    labels = labelled_rows(Path(cfg["labels"]))
    rows = [features[r.instance_id, r.submitter] for r in labels]
    if any(x is None for x in rows):
        raise ValueError("the stage run lacks evidence for a labelled pair")
    x = [r for r in rows if r is not None]
    names = select_features(list(x[0]), cfg["variant"], cfg["excluded_features"])
    run_dir = new_run(cfg, cfg["seed"])
    got = spread(
        x,
        [r.label for r in labels],
        [r.instance_id for r in labels],
        names,
        cfg["l2_grid"],
        cfg["k"],
        cfg["seeds"],
        cfg["left_out"],
        cfg["log_counts"],
    )
    write_summary(run_dir, {"wrong": sum(r.label for r in labels), "by_seed": got})
    print(run_dir)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
