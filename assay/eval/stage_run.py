"""Run verifier stages on the labelled dev pairs (M4, M5).

Run: `uv run python -m assay.eval.stage_run [config]`. Writes one JSON line per pair to
runs/<id>/outputs/stages.jsonl. Labels are never written next to the results here. Container
runs are cached, so a rerun resumes and retries only what had no evidence.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from itertools import count
from pathlib import Path
from threading import Lock

import yaml

from assay.eval.run import LabelRow, PairLoader, dev_pair_loader, labelled_rows
from assay.eval.verifiers import diff_stage, suite_stage
from assay.runs import new_run, write_summary
from assay.sandbox.batch import run_batch, workers_for
from assay.sandbox.cache import CachedSandbox
from assay.sandbox.docker import DockerSandbox
from assay.stages.base import Stage, StageContext
from assay.stages.static import StaticStage
from assay.stages.suite import image_for, suite_executed

Key = tuple[str, str, str]  # instance_id, repo, submitter


def select_rows(rows: Sequence[LabelRow], instances: Sequence[str] | None) -> list[LabelRow]:
    """Only the named instances; None means all."""
    if instances is None:
        return list(rows)
    if unknown := set(instances) - {r.instance_id for r in rows}:
        raise ValueError(f"no labelled dev pair for {sorted(unknown)}")
    return [r for r in rows if r.instance_id in instances]


def schedule(rows: Sequence[LabelRow]) -> list[Key]:
    """Slow repo first, and one pair per instance per round: pairs of an instance share their
    base runs, so running them side by side would only make workers wait for each other."""
    rank: Counter[str] = Counter()
    keyed = []
    for r in rows:
        keyed.append(((r.repo != "sympy/sympy", rank[r.instance_id]), r))
        rank[r.instance_id] += 1
    return [(r.instance_id, r.repo, r.submitter) for _, r in sorted(keyed, key=lambda t: t[0])]


def run_stages(
    pairs: Sequence[Key],
    load: PairLoader,
    stages: Sequence[Stage],
    context: StageContext,
    workers: int,
    out: Path,
    instance_done: Callable[[str], None] | None = None,
) -> Counter[str]:
    """`instance_done` is called after the last pair of each instance (to free its image);
    pairs then run grouped by instance."""
    if instance_done:
        pairs = sorted(pairs)
    left = Counter(k[0] for k in pairs)
    lock = Lock()
    loaded = {k: load(*k) for k in pairs}  # before the threads: the loader is not thread-safe
    finished = count(1)

    def job(key: Key) -> dict[str, object]:
        pair, state = loaded[key], "FAILED"
        try:
            got: dict[str, object] = {
                s.name: s.run(pair.instance, pair.candidate, context).model_dump() for s in stages
            }
            state = "ok"
            return got
        finally:  # printed as it happens: the batch returns only when every pair is done
            print(f"{next(finished)}/{len(pairs)} {key[0]} {key[2]} {state}", flush=True)
            with lock:
                left[key[0]] -= 1
                last = not left[key[0]]
            if last and instance_done:
                instance_done(key[0])

    lines: dict[Key, str] = {}
    counts: Counter[str] = Counter()
    for key, got, reason in run_batch(pairs, job, workers):
        counts["ok" if got is not None else "no_evidence"] += 1
        lines[key] = json.dumps(
            {
                "instance_id": key[0],
                "repo": key[1],
                "submitter": key[2],
                "stages": got,
                "reason": reason,
            },
            sort_keys=True,
        )
    out.write_text("".join(lines[k] + "\n" for k in sorted(lines)), "utf-8", newline="\n")
    return counts


def main(config_path: Path = Path("config/stages_dev.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    rows = select_rows(labelled_rows(Path(cfg["labels"])), cfg.get("instances"))
    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox(docker=cfg["docker"], memory=cfg["memory"], cpus=cfg["cpus"])
    sb = CachedSandbox(docker, Path(cfg["cache"]), docker.fingerprint, suite_executed)
    ncpu, mem = docker.capacity()
    gib = int(float(cfg["memory"].removesuffix("g")) * 1024**3)
    workers = workers_for(ncpu, mem, gib, float(cfg["cpus"]))
    build: dict[str, Callable[[], Stage]] = {
        "static": StaticStage,
        "suite": lambda: suite_stage(cfg),
        "diff": lambda: diff_stage(cfg, run_dir.name),
    }
    stages = [build[name]() for name in cfg.get("stages", ["static", "suite"])]
    load = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    print(f"{len(rows)} pairs, {workers} workers", flush=True)
    counts = run_stages(
        schedule(rows), load, stages, StageContext(sandbox=sb), workers,
        run_dir / "outputs" / "stages.jsonl",
        (lambda iid: docker.remove(image_for(iid))) if cfg.get("remove_images") else None,
    )  # fmt: skip
    per_repo: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        per_repo[r.repo].add(r.instance_id)
    summary = {
        "pairs": len(rows),
        "instances": {k: len(v) for k, v in sorted(per_repo.items())},
        "counts": dict(sorted(counts.items())),
        "workers": workers,
        "harness": docker.fingerprint,
        "cache_hits": sb.hits,
        "cache_misses": sb.misses,
        "executed_seconds": round(sum(sb.run_seconds), 1),
    }
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary), flush=True)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
