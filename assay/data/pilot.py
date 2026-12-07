"""M1 pilot: build labels for a few dev instances end to end.

Run: `uv run python -m assay.data.pilot` (config/pilot.yaml). Writes runs/<id>/outputs/ and
data/labels/pilot.csv. Container results are cached in .cache/sandbox/, so a rerun resumes.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import shutil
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


class CachedSandbox:
    """Caches only executed runs, so infrastructure failures are retried on the next run."""

    def __init__(self, inner: Sandbox, cache: Path) -> None:
        self.inner, self.cache = inner, cache

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        key = hashlib.sha256(f"{image}\n{timeout_s}\n{script}".encode()).hexdigest()
        path = self.cache / f"{key}.json"
        if path.exists():
            return RunResult.model_validate_json(path.read_text("utf-8"))
        res = self.inner.run(image, script, timeout_s)
        if executed(res):
            self.cache.mkdir(parents=True, exist_ok=True)
            path.write_text(res.model_dump_json(), "utf-8")
        return res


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
    ids = pick(by_repo, cfg["n_instances"], cfg["seed"])

    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox(docker=cfg["docker"], memory=cfg["memory"], cpus=cfg["cpus"])
    sb = CachedSandbox(docker, Path(".cache/sandbox"))
    rows: list[Row] = []
    distinct: dict[str, int] = {}
    for n, iid in enumerate(ids, 1):
        groups = lab.dedupe(lb.candidates(cache, iid, pool[iid]))
        distinct[iid] = len(groups)
        chosen = lab.sample(groups, cfg["k_candidates"], cfg["seed"])
        print(
            f"[{n}/{len(ids)}] {iid}: {len(pool[iid])} plausible, {len(groups)} distinct",
            flush=True,
        )
        rows += label_instance(insts[iid], golds[iid], chosen, sb, cfg["reps"], cfg["timeout_s"])
        docker.remove(golds[iid].image)  # disk: one instance image at a time (no-op if unused)

    out = run_dir / "outputs" / "pilot_labels.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(Row.model_fields))
        w.writeheader()
        for r in rows:
            w.writerow({**r.model_dump(), "broken": ";".join(r.broken)})
    Path("data/labels").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out, "data/labels/pilot.csv")
    counts = Counter(f"{r.status}:{r.label}" if r.status == "labelled" else r.status for r in rows)
    summary = {
        "instances": ids,
        "s3_entries": len(lb.s3_entries(cache)),
        "dev_with_plausible": sum(bool(v) for v in pool.values()),
        "plausible": {i: len(pool[i]) for i in ids},
        "distinct": distinct,
        "rows": len(rows),
        "counts": dict(sorted(counts.items())),
        "official_disagreements": sum(r.official_agree is False for r in rows),
    }
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
