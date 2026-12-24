"""Two checks behind the stage 3 result on dev (M5). Exploratory, made after seeing the ablation.

Run: `uv run python -m falsegreen.eval.stage3_checks [config]`. No model call and no container: it
reads the fitted models, the stage runs and the result cache.

1. strength.csv: is a gain due to a signal, or to the regularisation strength its model happened
   to choose? Every variant is scored out of fold at the same strengths.
2. majority.csv: when a patch differs from the majority (signal B), what did the majority do?
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml

from falsegreen.eval.fit_combiner import evidence_rows, load_features, select_features
from falsegreen.eval.metrics import average_precision
from falsegreen.eval.peers import PeerPool
from falsegreen.eval.run import dev_pair_loader, labelled_rows
from falsegreen.eval.verifiers import cached_docker
from falsegreen.runs import new_run, write_summary
from falsegreen.stages.combine import CrossFit, Features, fit
from falsegreen.stages.diff import MIN_VOTES
from falsegreen.stages.probe_run import observe

Result = tuple[str, str]
Seen = Result | None


def out_of_fold(
    rows: Sequence[Features],
    y: Sequence[int],
    groups: Sequence[str],
    names: Sequence[str],
    l2s: Sequence[float],
    fold_of: Mapping[str, int],
) -> list[float]:
    """P(wrong) of every pair from a model fitted on the other folds; l2s: one per fold."""
    models = []
    for f, l2 in enumerate(l2s):
        idx = [i for i, g in enumerate(groups) if fold_of[g] != f]
        models.append(fit([rows[i] for i in idx], [y[i] for i in idx], names, l2))
    return [models[fold_of[g]].prob(x) for g, x in zip(groups, rows, strict=True)]


def majority_case(base: Seen, mine: Seen, votes: Sequence[Result]) -> str | None:
    """Why a probe counts against a patch in signal B; None if it does not."""
    if mine is None or len(votes) < MIN_VOTES:
        return None
    top, count = Counter(votes).most_common(1)[0]
    if 2 * count <= len(votes) or mine == top:
        return None
    if base is None:
        return "base is unstable"
    if top == base:
        return "majority behaves like the unfixed code"
    return "majority changed the behaviour"


def _write(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(config_path: Path = Path("config/stage3_checks.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    comb = yaml.safe_load(Path(cfg["combiner"]).read_text("utf-8"))
    diff = yaml.safe_load(Path(cfg["diff"]).read_text("utf-8"))
    features = load_features(*map(Path, comb["stage_runs"]))
    fitted = evidence_rows(labelled_rows(Path(comb["labels"])), features)
    rows = [x for _, x in fitted]
    labels = [r for r, _ in fitted]
    y, groups = [r.label for r, _ in fitted], [r.instance_id for r, _ in fitted]
    dump = json.loads((Path(cfg["combiner_run"]) / "outputs" / "models.json").read_text("utf-8"))
    models = {v: CrossFit.model_validate(m) for v, m in dump.items()}
    run_dir = new_run(cfg, comb["seed"])

    chosen = {v: [f.l2 for f in m.folds] for v, m in models.items()}
    settings = {f"chosen by {v}": l2s for v, l2s in chosen.items()}
    settings |= {f"{l2} in every fold": [l2] * comb["k"] for l2 in comb["l2_grid"]}
    strength: list[dict[str, object]] = []
    for setting, l2s in settings.items():
        row: dict[str, object] = {"strengths": setting}
        for v, entries in comb["variants"].items():
            names = select_features(list(rows[0]), entries, comb["excluded_features"])
            s = out_of_fold(rows, y, groups, names, l2s, models[v].fold_of)
            row[v] = round(average_precision(y, s), 4)
            rest = [
                i for i, r in enumerate(labels) if [r.instance_id, r.submitter] != cfg["leave_out"]
            ]
            row[f"{v}, without the outlier"] = round(
                average_precision([y[i] for i in rest], [s[i] for i in rest]), 4
            )
        strength.append(row)
        print(row, flush=True)
    _write(run_dir / "outputs" / "strength.csv", strength)

    probes: dict[tuple[str, str | None], list[dict[str, object]]] = {}
    for line in (Path(cfg["probe_run"]) / "outputs/probes.jsonl").read_text("utf-8").splitlines():
        r = json.loads(line)
        probes[r["instance_id"], r["submitter"]] = r["probes"]
    load = dev_pair_loader(Path(diff["dataset"]), Path(diff["experiments"]))
    pool = PeerPool(Path(diff["experiments"]), diff["diff"]["peers"], diff["seed"])
    box, limit = cached_docker(diff), diff["diff"]["probe_timeout_s"]
    cases: list[dict[str, object]] = []
    on_bug: Counter[str] = Counter()  # issue checks that fail on base and that some patch passes
    for lr in labels:
        pair = load(lr.instance_id, lr.repo, lr.submitter)
        peers = pool.peers(lr.instance_id, pair.candidate)
        for kind, key in (("issue", None), ("change", lr.submitter)):
            batch = probes[lr.instance_id, key]
            codes = [str(p["code"]) for p in batch]
            base, mine, *others = (
                observe(box, pair.instance, patch, codes, limit).results
                for patch in (None, pair.candidate.patch, *(p.patch for p in peers))
            )
            for i, probe in enumerate(batch):
                votes = [v for o in others if (v := o[i])]
                seen = [r for r in (mine[i], *votes) if r]
                b = base[i]
                fails_before = kind == "issue" and probe["fails_before_fix"] and b and b[0] != "ok"
                if fails_before and len(votes) >= MIN_VOTES and any(r[0] == "ok" for r in seen):
                    failing = 2 * sum(r[0] != "ok" for r in votes) > len(votes)
                    on_bug["most other patches fail" if failing else "they do not"] += 1
                case = majority_case(b, mine[i], votes)
                if case:
                    cases.append(
                        {
                            "instance_id": lr.instance_id,
                            "submitter": lr.submitter,
                            "label": lr.label,
                            "kind": kind,
                            "case": case,
                            "expects_change": probe.get("issue_expects_change", ""),
                            "purpose": probe["purpose"],
                        }
                    )
    _write(run_dir / "outputs" / "majority.csv", cases)
    counts = Counter((f"label {c['label']}", str(c["case"])) for c in cases)
    summary = {
        "probes_against_a_patch": {f"{a}: {b}": n for (a, b), n in sorted(counts.items())},
        "patches": {
            f"label {v}": len(
                {(c["instance_id"], c["submitter"]) for c in cases if c["label"] == v}
            )
            for v in (0, 1)
        },
        "valid_issue_checks_per_patch": dict(sorted(on_bug.items())),
        "cache_misses": len(box.run_seconds),
    }
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
