"""Build labels for dev instances end to end (M1 pilot, M2 full dev run).

Run: `uv run python -m falsegreen.data.pilot [config]` (default config/pilot.yaml; the full dev run
is config/labels_dev.yaml). Writes runs/<id>/outputs/ and data/labels/<output>.csv. Container
results are cached in runs/cache/ (gitignored), so a rerun resumes where it stopped.
"""

from __future__ import annotations

import csv
import json
import random
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from falsegreen.data import labels as lab
from falsegreen.data import leaderboard as lb
from falsegreen.data.models import Candidate, Gold, Instance
from falsegreen.data.split import dev_ids
from falsegreen.data.swebench import load_gold, load_instances
from falsegreen.runs import new_run, write_summary
from falsegreen.sandbox.batch import run_batch, workers_for
from falsegreen.sandbox.cache import CachedSandbox
from falsegreen.sandbox.docker import DockerSandbox, RunResult, Sandbox, with_patch
from falsegreen.sandbox.testlog import apply_failed, executed


class Row(BaseModel):
    instance_id: str
    repo: str
    submitter: str
    group_size: int  # entries that submitted this same patch
    e_mode: str  # "extended" or "official" (gold run of E timed out)
    status: str  # labelled | gold_broken | timeout | apply_failed | infra_error
    label: int | None
    broken: list[str]
    official_agree: bool | None  # our run of the official tests also says "resolved"
    seconds: float
    reason: str = ""  # why an instance-level infrastructure failure happened


def pick(by_repo: Mapping[str, Sequence[str]], n: int, seed: int) -> list[str]:
    """n ids, allocated to repos by largest remainder, sampled with the seed."""
    total = sum(len(v) for v in by_repo.values())
    quota = {r: n * len(v) / total for r, v in by_repo.items()}
    alloc = {r: int(q) for r, q in quota.items()}
    for r in sorted(quota, key=lambda r: (alloc[r] - quota[r], r))[: n - sum(alloc.values())]:
        alloc[r] += 1
    rng = random.Random(seed)
    return sorted(i for r in sorted(by_repo) for i in rng.sample(sorted(by_repo[r]), alloc[r]))


def _runs(
    sb: Sandbox, image: str, patch: str, script: str, reps: int, timeout: int
) -> list[RunResult]:
    return [
        sb.run(image, with_patch(patch, script) + f"# assay rep {n}\n", timeout)
        for n in range(reps)
    ]


def label_instance(
    inst: Instance,
    gold: Gold,
    chosen: Sequence[tuple[Candidate, int]],
    sb: Sandbox,
    reps: int,
    timeout_s: int,
) -> list[Row]:
    files = lab.official_files(gold.test_patch)
    e_mode = "extended"
    script = lab.build_script(
        gold.eval_script, gold.test_patch, inst.base_commit, extended=True, repo=inst.repo
    )
    gold_runs = _runs(sb, gold.image, gold.patch, script, reps, timeout_s)
    if all(executed(r) for r in gold_runs) and any(r.timed_out for r in gold_runs):
        e_mode = "official"
        script = lab.build_script(
            gold.eval_script, gold.test_patch, inst.base_commit, extended=False, repo=inst.repo
        )
        gold_runs = _runs(sb, gold.image, gold.patch, script, reps, timeout_s)
    gold_infra = not all(executed(r) for r in gold_runs)
    gold_st = [lab.parse_log(inst.repo, r.log) for r in gold_runs]
    gold_ok = not any(r.timed_out for r in gold_runs) and all(
        lab.officially_resolved(inst.repo, st, gold.fail_to_pass, gold.pass_to_pass, files)
        for st in gold_st
    )
    rows = []
    for cand, size in chosen:
        common = dict(
            instance_id=inst.instance_id,
            repo=inst.repo,
            submitter=cand.submitter,
            group_size=size,
            e_mode=e_mode,
            broken=[],
        )
        if gold_infra or not gold_ok:
            status = "infra_error" if gold_infra else "gold_broken"
            rows.append(Row(**common, status=status, label=None, official_agree=None, seconds=0.0))
            continue
        runs = _runs(sb, gold.image, cand.patch, script, reps, timeout_s)
        secs = sum(r.seconds for r in runs)
        unlabelled = (
            "apply_failed"
            if any(apply_failed(r.log) for r in runs)
            else "infra_error"
            if not all(executed(r) for r in runs)
            else "timeout"
            if any(r.timed_out for r in runs)
            else None
        )
        if unlabelled:
            rows.append(
                Row(**common, status=unlabelled, label=None, official_agree=None, seconds=secs)
            )
            continue
        st = [lab.parse_log(inst.repo, r.log) for r in runs]
        value, broken = lab.label(gold_st, st)
        agree = lab.officially_resolved(
            inst.repo, st[0], gold.fail_to_pass, gold.pass_to_pass, files
        )
        common["broken"] = broken
        rows.append(
            Row(**common, status="labelled", label=value, official_agree=agree, seconds=secs)
        )
    return rows


def instance_ids(by_repo: dict[str, list[str]], cfg: dict[str, Any]) -> list[str]:
    """`instances`: only these (a relabelling); else `n_instances` drawn per repo, or all."""
    every = sorted(i for v in by_repo.values() for i in v)
    if named := cfg.get("instances"):
        if unknown := set(named) - set(every):
            raise ValueError(
                f"not eligible instances with a plausible candidate: {sorted(unknown)}"
            )
        return sorted(named)
    n = cfg.get("n_instances")  # None: every dev instance with a plausible candidate
    return pick(by_repo, n, cfg["seed"]) if n else every


def write_pairs(rows: Sequence[Row], path: Path) -> Path:
    """Every pair with its status and nothing about its label: what the stage runners read."""
    cols = ["instance_id", "repo", "submitter", "status"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        w.writerows([getattr(r, c) for c in cols] for r in rows)
    return path


def status_counts(rows: Sequence[Row], blind: bool) -> dict[str, int]:
    """Pairs per status; per label too, unless blind (held-out instances before the M7 run may
    show only counts per status: pre-registration, 2026-12-16)."""
    counts = Counter(
        r.status if blind or r.status != "labelled" else f"{r.status}:{r.label}" for r in rows
    )
    return dict(sorted(counts.items()))


def label_only_extras(rows: Sequence[Row], blind: bool) -> dict[str, int]:
    """Summary figures that tell how many patches are wrong: never in a blind summary."""
    return {} if blind else {"official_disagreements": sum(r.official_agree is False for r in rows)}


def main(config_path: Path = Path("config/pilot.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    if cfg.get("output") == "held_out":  # D-056: only the blind held-out job writes that table
        raise ValueError("the held-out table is written by the blind held-out job only (D-056)")
    label(cfg, dev_ids(part=cfg.get("part", "dev")), blind=False)  # see READABLE in split.py


def label(cfg: dict[str, Any], eligible: Sequence[str], blind: bool) -> Path:
    """Labels the instances of `eligible` that have a plausible candidate; returns the run."""
    dataset = Path(cfg["dataset"])
    insts = {i.instance_id: i for i in load_instances(dataset)}
    golds = load_gold(dataset)
    cache = Path("data/raw/experiments")
    pool = lb.plausible(cache, eligible)
    by_repo: dict[str, list[str]] = defaultdict(list)
    for iid in eligible:
        if pool[iid]:
            by_repo[insts[iid].repo].append(iid)
    ids = instance_ids(by_repo, cfg)

    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox.from_config(cfg)
    sb = CachedSandbox(docker, Path(cfg.get("cache", "runs/cache")), docker.version, executed)
    ncpu, mem = docker.capacity()
    workers = cfg.get("workers") or workers_for(
        ncpu, mem, docker.max_memory_bytes, float(cfg["cpus"])
    )
    distinct: dict[str, int] = {}
    disk: dict[str, int] = {}

    def job(iid: str) -> list[Row]:
        groups = lab.dedupe(lb.candidates(cache, iid, pool[iid]))
        distinct[iid] = len(groups)
        chosen = lab.sample(groups, cfg["k_candidates"], cfg["seed"])
        print(f"{iid}: {len(pool[iid])} plausible, {len(groups)} distinct", flush=True)
        image = golds[iid].image
        try:
            rows = label_instance(insts[iid], golds[iid], chosen, sb, cfg["reps"], cfg["timeout_s"])
            disk[iid] = docker.image_size(image)  # 0 if every run was cached (never pulled)
        finally:
            docker.remove(image)  # disk: images do not pile up
        return rows

    rows: list[Row] = []
    for iid, got, reason in run_batch(ids, job, workers):
        if got is None:  # the instance failed outside any container run: recorded, not fatal
            inst = insts[iid]
            rows.append(
                Row(
                    instance_id=iid,
                    repo=inst.repo,
                    submitter="",
                    group_size=0,
                    e_mode="",
                    status="infra_error",
                    label=None,
                    broken=[],
                    official_agree=None,
                    seconds=0.0,
                    reason=reason,
                )
            )
            print(f"{iid}: FAILED {reason}", flush=True)
        else:
            rows += got

    name = cfg.get("output", "pilot")
    out = run_dir / "outputs" / f"{name}_labels.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(Row.model_fields))
        w.writeheader()
        for r in rows:
            w.writerow({**r.model_dump(), "broken": ";".join(r.broken)})
    Path("data/labels").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out, f"data/labels/{name}.csv")
    if blind:  # the stage runners read this list, never the label table (D-058)
        pairs = write_pairs(rows, run_dir / "outputs" / f"{name}_pairs.csv")
        shutil.copyfile(pairs, f"data/labels/{name}_pairs.csv")
    secs = sb.run_seconds
    sizes = [v for v in disk.values() if v]
    summary = {
        "instances": ids,
        "s3_entries": len(lb.s3_entries(cache)),
        "with_plausible": sum(bool(v) for v in pool.values()),
        "without_plausible": sorted(i for i in eligible if not pool[i]),  # counted, not labelled
        "plausible": {i: len(pool[i]) for i in ids},
        "distinct": distinct,
        "rows": len(rows),
        "counts": status_counts(rows, blind),
        "workers": workers,
        "engine": {"cpus": ncpu, "memory_bytes": mem},
        "harness": docker.fingerprint,
        "container_runs": {
            "cache_hits": sb.hits,
            "cache_misses": sb.misses,
            "hit_rate": round(sb.hits / max(1, sb.hits + sb.misses), 4),
            "seconds_mean": round(statistics.mean(secs), 1) if secs else None,
            "seconds_median": round(statistics.median(secs), 1) if secs else None,
        },
        "image_bytes": {
            "instances_measured": len(sizes),
            "mean": int(statistics.mean(sizes)) if sizes else None,
            "max": max(sizes, default=None),
        },
    }
    summary |= label_only_extras(rows, blind)
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary, indent=1))
    return run_dir


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
