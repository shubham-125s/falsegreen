"""How much of stage 2's signal comes from the tests that also made the labels? (M4)

Run: `uv run python -m falsegreen.eval.overlap`. Scoring code: it reads gold data, so no verifier
may import it. The labels come from tests in a few folders (E in the pre-registration), and stage 2
runs the whole suite, which includes them. This divides stage 2's new failures into tests inside
E and outside E, and scores "any new failure" with each part alone.
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import yaml

from falsegreen.data.labels import official_files
from falsegreen.data.swebench import load_gold
from falsegreen.eval import bootstrap as bs
from falsegreen.eval import metrics as m
from falsegreen.eval.run import dev_pair_loader, labelled_rows
from falsegreen.eval.verifiers import cached_docker, suite_stage
from falsegreen.runs import new_run, write_summary
from falsegreen.stages.base import StageContext

PREFIX = "newly failing: "


def label_files(test_patch: str, e_mode: str) -> Callable[[str], bool]:
    """Is a test file one of those the instance's labels were made from?"""
    official = set(official_files(test_patch))
    folders = {str(PurePosixPath(f).parent) for f in official}
    if e_mode == "official":
        return lambda path: path in official
    return lambda path: path in official or str(PurePosixPath(path).parent) in folders


def main(config_path: Path = Path("config/stages_dev.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    ev = yaml.safe_load(Path("config/eval_dev.yaml").read_text("utf-8"))
    rows = labelled_rows(Path(cfg["labels"]))
    with Path(cfg["labels"]).open(encoding="utf-8", newline="") as fh:
        mode = {r["instance_id"]: r["e_mode"] for r in csv.DictReader(fh)}
    golds = load_gold(Path(cfg["dataset"]))
    load = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    stage, context = suite_stage(cfg, sys.maxsize), StageContext(sandbox=cached_docker(cfg))
    run_dir = new_run(cfg | {"resamples": ev["resamples"]}, cfg["seed"])
    parts: dict[str, list[float]] = {"all": [], "inside": [], "outside": []}
    by_test: dict[int, Counter[str]] = {0: Counter(), 1: Counter()}
    alone: Counter[str] = Counter()  # correct patches whose only new failure is this test
    with (run_dir / "outputs" / "overlap.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["instance_id", "submitter", "label", "new_inside", "new_outside"])
        for r in rows:
            pair = load(r.instance_id, r.repo, r.submitter)
            got = stage.run(pair.instance, pair.candidate, context)
            new = [e.removeprefix(PREFIX) for e in got.evidence if e.startswith(PREFIX)]
            inside = label_files(golds[r.instance_id].test_patch, mode[r.instance_id])
            n_in = sum(inside(t.split("::")[0]) for t in new)
            n_out = len(new) - n_in
            w.writerow([r.instance_id, r.submitter, r.label, n_in, n_out])
            for name, n in (("all", len(new)), ("inside", n_in), ("outside", n_out)):
                parts[name].append(float(n > 0))
            by_test[r.label].update(new)
            if r.label == 0 and len(new) == 1:
                alone[new[0]] += 1
    y = [r.label for r in rows]
    draws = bs.resample_instances([r.instance_id for r in rows], ev["resamples"], cfg["seed"])
    summary: dict[str, object] = {"pairs": len(y), "wrong": sum(y)}
    for name, s in parts.items():

        def ap(idx: list[int], s: list[float] = s) -> float:
            return m.average_precision([y[i] for i in idx], [s[i] for i in idx])

        ci = bs.interval(ap, draws, bs.SECONDARY, ap(list(range(len(y)))))
        summary[name] = {
            "wrong_flagged": sum(1 for a, b in zip(y, s, strict=True) if a and b),
            "correct_flagged": sum(1 for a, b in zip(y, s, strict=True) if not a and b),
            "pr_auc": ci.point,
            "pr_auc_95": [ci.lo, ci.hi],
        }
    summary["tests_failing_most_on_correct_patches"] = dict(by_test[0].most_common(8))
    summary["only_failure_on_correct_patches"] = dict(alone.most_common(8))
    write_summary(run_dir, summary)
    print(run_dir)


if __name__ == "__main__":
    main()
