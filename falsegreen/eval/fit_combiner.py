"""Fit the combiner on the dev labels (M4).

Run: `uv run python -m falsegreen.eval.fit_combiner [config]`. Reads the features of a stage run and
the dev labels; writes runs/<id>/outputs/models.json (one cross-fitted model per variant) and
coefficients.csv. The strength is chosen again inside each training fold (nested), so a dev
pair's score never depends on its own instance's labels.
"""

from __future__ import annotations

import csv
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml

from falsegreen.eval.run import LabelRow, labelled_rows
from falsegreen.runs import new_run, write_summary
from falsegreen.stages.combine import CrossFit, Features, choose_l2, fit, folds


def cross_fit(
    rows: Sequence[Features],
    y: Sequence[int],
    groups: Sequence[str],
    names: Sequence[str],
    grid: Sequence[float],
    k: int,
    seed: int,
    log_counts: Sequence[str] = (),
) -> CrossFit:
    def tuned(idx: Sequence[int]) -> tuple[list[Features], list[int], float]:
        x, yy, gg = [rows[i] for i in idx], [y[i] for i in idx], [groups[i] for i in idx]
        return x, yy, choose_l2(x, yy, gg, names, grid, k, seed, log_counts)

    fold_of = folds(groups, k, seed)
    models = []
    for f in range(k):
        x, yy, l2 = tuned([i for i, g in enumerate(groups) if fold_of[g] != f])
        models.append(fit(x, yy, names, l2, log_counts))
    x, yy, l2 = tuned(range(len(rows)))
    return CrossFit(final=fit(x, yy, names, l2, log_counts), folds=models, fold_of=fold_of)


def select_features(
    available: Sequence[str], wanted: Sequence[str], excluded: Sequence[str]
) -> list[str]:
    """`wanted` holds stages ("suite") or single signals of a stage ("diff.change")."""

    def belongs(feature: str, entry: str) -> bool:
        return feature.startswith(entry + ("_" if "." in entry else "."))

    for entry in wanted:
        if not any(belongs(f, entry) for f in available):
            raise ValueError(f"no feature belongs to {entry!r}")
    return [
        f for f in sorted(available) if any(belongs(f, e) for e in wanted) and f not in excluded
    ]


Rows = dict[tuple[str, str], dict[str, float] | None]


def load_features(*stage_runs: Path) -> Rows:
    """(instance, submitter) -> {"stage.feature": value}, joined over runs on the same pairs.
    None: at least one of the runs has no evidence for the pair."""
    first, *rest = (_load_run(r) for r in stage_runs)
    for other in rest:
        if other.keys() != first.keys():
            raise ValueError("the stage runs cover different pairs")
        for key, features in other.items():
            got = first[key]
            first[key] = None if got is None or features is None else got | features
    return first


def evidence_rows(
    labels: Sequence[LabelRow], features: Rows
) -> list[tuple[LabelRow, dict[str, float]]]:
    """The labelled pairs a model can be fitted on. A pair in no run at all is a KeyError."""
    joined = [(r, features[r.instance_id, r.submitter]) for r in labels]
    return [(r, x) for r, x in joined if x is not None]


def _load_run(stage_run: Path) -> Rows:
    out: Rows = {}
    for line in (stage_run / "outputs" / "stages.jsonl").read_text("utf-8").splitlines():
        r = json.loads(line)
        stages = r["stages"]
        out[r["instance_id"], r["submitter"]] = stages and {
            f"{s}.{f}": v for s, got in stages.items() for f, v in got["features"].items()
        }
    return out


def main(config_path: Path = Path("config/combiner.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    features = load_features(*map(Path, cfg["stage_runs"]))
    labels = labelled_rows(Path(cfg["labels"]))
    fitted = evidence_rows(labels, features)
    rows = [x for _, x in fitted]
    y, groups = [r.label for r, _ in fitted], [r.instance_id for r, _ in fitted]
    run_dir = new_run(cfg, cfg["seed"])
    log_counts = cfg.get("log_counts", [])  # configs of M4 to M6 have none
    if missing := set(log_counts) - set(rows[0]):
        raise ValueError(f"log_counts names unknown features: {sorted(missing)}")
    models = {}
    for variant, stages in cfg["variants"].items():
        names = select_features(list(rows[0]), stages, cfg["excluded_features"])
        models[variant] = cross_fit(
            rows, y, groups, names, cfg["l2_grid"], cfg["k"], cfg["seed"], log_counts
        )
    out = run_dir / "outputs"
    dump = {v: m.model_dump() for v, m in models.items()}
    (out / "models.json").write_text(json.dumps(dump, indent=1, sort_keys=True) + "\n", "utf-8")
    with (out / "coefficients.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["variant", "feature", "coef_per_sd", "fold_min", "fold_max", "mean", "sd"])
        for v, m in models.items():
            for name, c in sorted(m.final.coef.items(), key=lambda t: -abs(t[1])):
                per_fold = [x.coef[name] for x in m.folds]
                cells = (c, min(per_fold), max(per_fold), m.final.mean[name], m.final.scale[name])
                w.writerow([v, name, *(f"{q:.4f}" for q in cells)])
    strengths = {
        v: {"final": m.final.l2, "folds": [x.l2 for x in m.folds]} for v, m in models.items()
    }
    summary = {
        "pairs": len(labels),
        "wrong": sum(r.label for r in labels),
        "instances": len({r.instance_id for r in labels}),
        "not_fitted": len(labels) - len(fitted),  # no evidence in one of the stage runs
        "l2": strengths,
    }
    write_summary(run_dir, summary)
    print(run_dir)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
