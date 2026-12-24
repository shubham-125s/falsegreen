"""Run a registered verifier on the dev labels and write a report (M3).

Usage: `uv run python -m falsegreen.eval.run --verifier b0` (or `make eval VERIFIER=b0`).
Writes runs/<id>/outputs/predictions.csv, outputs/labels.csv and runs/<id>/report/.

Order matters for hard rule 1: every prediction is made from a `Pair` (instance and
candidate patch) before any label is written next to it. Only `data/labels/dev.csv` is read,
never the test split.
"""

from __future__ import annotations

import argparse
import csv
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from falsegreen.data import leaderboard as lb
from falsegreen.data.models import Candidate
from falsegreen.data.swebench import load_instances
from falsegreen.eval.report import write_report
from falsegreen.eval.verifiers import REGISTRY, Pair, Prediction, Verifier
from falsegreen.llm.gateway import LedgerEntry
from falsegreen.runs import new_run, write_summary

PairLoader = Callable[[str, str, str], Pair]  # (instance_id, repo, submitter) -> Pair


class PairRow(BaseModel):
    model_config = ConfigDict(frozen=True)
    instance_id: str
    repo: str
    submitter: str


class LabelRow(PairRow):
    label: int


def pair_rows(table: Path) -> list[PairRow]:
    """The labelled pairs of a label table or of a pair list, without their labels: what the
    stage runners need. The held-out set has a pair list only (D-058)."""
    with table.open(encoding="utf-8", newline="") as f:
        rows = [
            PairRow(instance_id=r["instance_id"], repo=r["repo"], submitter=r["submitter"])
            for r in csv.DictReader(f)
            if r["status"] == "labelled"
        ]
    return sorted(rows, key=lambda r: (r.instance_id, r.submitter))


def labelled_rows(labels_csv: Path) -> list[LabelRow]:
    """Pairs with a label (status `labelled`), sorted by instance and submitter."""
    with labels_csv.open(encoding="utf-8", newline="") as f:
        rows = [
            LabelRow(
                instance_id=r["instance_id"],
                repo=r["repo"],
                submitter=r["submitter"],
                label=int(r["label"]),
            )
            for r in csv.DictReader(f)
            if r["status"] == "labelled"
        ]
    return sorted(rows, key=lambda r: (r.instance_id, r.submitter))


def _write(path: Path, header: list[str], rows: Sequence[Sequence[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _ledger_costs(path: Path) -> list[float]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [LedgerEntry.model_validate_json(ln).cost_usd for ln in lines if ln.strip()]


Scored = tuple[Prediction, float, float]  # prediction, dollars, seconds


def predict_all(
    verifier: Verifier,
    pairs: Sequence[PairRow],
    load_pair: PairLoader,
    ledger: Path = Path("runs/ledger.jsonl"),
    clock: Callable[[], float] = time.perf_counter,
) -> list[Scored]:
    """Every prediction, from the pairs alone: no label is read here."""
    out: list[Scored] = []
    for r in pairs:
        pair = load_pair(r.instance_id, r.repo, r.submitter)
        before, start = len(_ledger_costs(ledger)), clock()
        p = verifier.predict(pair)
        # to 0.1 s, so that timer noise does not make two runs of the same verifier differ
        seconds = round(clock() - start + p.replayed_seconds, 1)
        out.append((p, sum(_ledger_costs(ledger)[before:]) + p.replayed_dollars, seconds))
    return out


def write_eval(
    run_dir: Path, name: str, scored: Sequence[Scored], rows: Sequence[LabelRow]
) -> None:
    """Predictions, then the labels joined to them, then the summary."""
    if [(p.instance_id, p.submitter) for p, _, _ in scored] != [
        (r.instance_id, r.submitter) for r in rows
    ]:
        raise ValueError("the labelled pairs are not the pairs that were predicted")
    out = run_dir / "outputs"
    out.mkdir(parents=True, exist_ok=True)
    _write(
        out / "predictions.csv",
        ["instance_id", "submitter", "p_wrong", "verdict", "dollars", "seconds"],
        [[p.instance_id, p.submitter, repr(p.p_wrong), p.verdict, repr(float(usd)), repr(secs)]
         for p, usd, secs in scored],
    )  # fmt: skip
    _write(
        out / "labels.csv",
        ["instance_id", "repo", "submitter", "label"],
        [[r.instance_id, r.repo, r.submitter, r.label] for r in rows],
    )
    verdicts = Counter(p.verdict for p, _, _ in scored)
    write_summary(run_dir, {
        "verifier": name,
        "instances": len({r.instance_id for r in rows}),
        "pairs": len(rows),
        "wrong": sum(r.label for r in rows),
        "verdicts": {v: verdicts[v] for v in ("trust", "review", "reject")},
        "without_evidence": sum(p.no_evidence for p, _, _ in scored),
    })  # fmt: skip


def run_eval(
    cfg: dict[str, Any],
    verifier: Verifier,
    labels_csv: Path,
    load_pair: PairLoader,
    run_dir: Path,
    ledger: Path = Path("runs/ledger.jsonl"),
    clock: Callable[[], float] = time.perf_counter,
) -> None:
    # labels are read only after every prediction exists (hard rule 1)
    scored = predict_all(verifier, pair_rows(labels_csv), load_pair, ledger, clock)
    write_eval(run_dir, verifier.name, scored, labelled_rows(labels_csv))


def dev_pair_loader(dataset: Path, experiments: Path) -> PairLoader:
    """Instances from the pinned dataset, patches from the leaderboard cache (no download)."""
    insts = {i.instance_id: i for i in load_instances(dataset)}

    def offline(url: str) -> bytes:
        raise RuntimeError(f"not in data/raw/experiments: {url} (run the M2 labelling first)")

    logs = lb.s3_entries(experiments, offline)
    patches: dict[tuple[str, str], Candidate] = {}

    def load(instance_id: str, repo: str, submitter: str) -> Pair:
        key = (instance_id, submitter)
        if key not in patches:
            got = lb.candidates(experiments, instance_id, [submitter], offline, logs)
            if len(got) != 1:
                raise RuntimeError(f"no cached patch for {instance_id} by {submitter}")
            patches[key] = got[0]
        return Pair(instance=insts[instance_id], candidate=patches[key])

    return load


def main(argv: Sequence[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verifier", required=True, choices=sorted(REGISTRY))
    ap.add_argument("--config", default="config/eval_dev.yaml")
    args = ap.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    cfg["verifier"] = args.verifier
    run_dir = new_run(cfg, cfg["seed"])
    loader = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    run_eval(cfg, REGISTRY[args.verifier](), Path(cfg["labels"]), loader, run_dir)
    report = write_report(run_dir, cfg, args.verifier)
    print(report)
    return report


if __name__ == "__main__":
    main()
