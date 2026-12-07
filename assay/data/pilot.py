"""Build labels for dev instances end to end (M1 pilot, M2 full dev run).

Run: `uv run python -m assay.data.pilot [config]` (default config/pilot.yaml; the full dev run
is config/labels_dev.yaml). Writes runs/<id>/outputs/ and data/labels/<output>.csv. Container
results are cached in runs/cache/ (gitignored), so a rerun resumes where it stopped.
"""

from __future__ import annotations

import csv
import json
import random
import re
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel

from assay.data import labels as lab
from assay.data import leaderboard as lb
from assay.data.models import Candidate, Gold, Instance
from assay.data.split import dev_ids
from assay.data.swebench import load_gold, load_instances
from assay.runs import new_run, write_summary
from assay.sandbox.batch import run_batch, workers_for
from assay.sandbox.cache import CachedSandbox
from assay.sandbox.docker import DockerSandbox, RunResult, Sandbox, with_patch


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


# bash's report of a child killed by SIGKILL (the OOM killer): its tests are missing, not failed
KILLED = re.compile(r"line \d+: +\d+ Killed")


def executed(r: RunResult) -> bool:
    """The run is evidence: it reported a failed patch apply, timed out in the tests, or ran
    the tests to the end marker with no process killed on the way.

    Anything else (a container that never started or died, an OOM kill) is no evidence about
    the patch and must never become a label: "tests missing" would read as "wrong".
    """
    if "ASSAY_APPLY_FAILED" in r.log:
        return True
    if lab.START not in r.log:
        return False
    return r.timed_out or (lab.END in r.log and not KILLED.search(r.log))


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
    script = lab.build_script(gold.eval_script, gold.test_patch, inst.base_commit, extended=True)
    gold_runs = _runs(sb, gold.image, gold.patch, script, reps, timeout_s)
    if all(executed(r) for r in gold_runs) and any(r.timed_out for r in gold_runs):
        e_mode = "official"
        script = lab.build_script(
            gold.eval_script, gold.test_patch, inst.base_commit, extended=False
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
            if any("ASSAY_APPLY_FAILED" in r.log for r in runs)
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


def _gib(mem: str) -> int:
    return int(float(mem.lower().removesuffix("g")) * 1024**3)


def main(config_path: Path = Path("config/pilot.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    dataset = Path(cfg["dataset"])
    insts = {i.instance_id: i for i in load_instances(dataset)}
    golds = load_gold(dataset)
    cache = Path("data/raw/experiments")
    dev = dev_ids()
    pool = lb.plausible(cache, dev)
    by_repo: dict[str, list[str]] = defaultdict(list)
    for iid in dev:
        if pool[iid]:
            by_repo[insts[iid].repo].append(iid)
    n = cfg.get("n_instances")  # None: every dev instance with a plausible candidate
    ids = pick(by_repo, n, cfg["seed"]) if n else sorted(i for v in by_repo.values() for i in v)

    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox(docker=cfg["docker"], memory=cfg["memory"], cpus=cfg["cpus"])
    sb = CachedSandbox(docker, Path(cfg.get("cache", "runs/cache")), docker.fingerprint, executed)
    ncpu, mem = docker.capacity()
    workers = cfg.get("workers") or workers_for(ncpu, mem, _gib(cfg["memory"]), float(cfg["cpus"]))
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
    counts = Counter(f"{r.status}:{r.label}" if r.status == "labelled" else r.status for r in rows)
    secs = sb.run_seconds
    sizes = [v for v in disk.values() if v]
    summary = {
        "instances": ids,
        "s3_entries": len(lb.s3_entries(cache)),
        "dev_with_plausible": sum(bool(v) for v in pool.values()),
        "plausible": {i: len(pool[i]) for i in ids},
        "distinct": distinct,
        "rows": len(rows),
        "counts": dict(sorted(counts.items())),
        "official_disagreements": sum(r.official_agree is False for r in rows),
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
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
