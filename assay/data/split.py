"""Create the dev/test split once: stratified by repo, fixed seed, never overwritten (rule 3).

Run: `uv run python -m assay.data.split` (reads config/split.yaml, records a run in runs/).
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

import yaml

from assay.data.models import Instance
from assay.data.swebench import load_instances
from assay.runs import new_run, write_summary


def select(instances: Iterable[Instance], repos: Iterable[str]) -> dict[str, list[str]]:
    keep = set(repos)
    by_repo: dict[str, list[str]] = defaultdict(list)
    for inst in instances:
        if inst.repo in keep:
            by_repo[inst.repo].append(inst.instance_id)
    return dict(by_repo)


def split_ids(
    by_repo: Mapping[str, Iterable[str]], test_frac: float, seed: int
) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    dev: list[str] = []
    test: list[str] = []
    for repo in sorted(by_repo):
        ids = sorted(by_repo[repo])
        rng.shuffle(ids)
        k = int(len(ids) * test_frac)  # floor: odd counts give the extra instance to dev
        test += ids[:k]
        dev += ids[k:]
    return sorted(dev), sorted(test)


def dev_ids(root: Path = Path("data/splits")) -> list[str]:
    """The dev ids: the only split file any code outside assay/eval/final.py may read."""
    return (root / "dev_ids.txt").read_text("utf-8").split()


def main(config_path: Path = Path("config/split.yaml"), out: Path = Path("data/splits")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    by_repo = select(load_instances(Path(cfg["dataset"])), cfg["repos"])
    dev, test = split_ids(by_repo, cfg["test_frac"], cfg["seed"])
    run_dir = new_run(cfg, cfg["seed"])
    out.mkdir(parents=True, exist_ok=True)
    for name, ids in (("dev_ids.txt", dev), ("test_ids.txt", test)):
        with (out / name).open("x", encoding="utf-8") as f:  # "x": refuse to overwrite a split
            f.write("\n".join(ids) + "\n")
    counts = {
        r: {"dev": sum(i in set(dev) for i in v), "test": sum(i in set(test) for i in v)}
        for r, v in sorted(by_repo.items())
    }
    write_summary(run_dir, {"dev": len(dev), "test": len(test), "by_repo": counts})
    print(run_dir, len(dev), len(test), counts)


if __name__ == "__main__":
    main()
