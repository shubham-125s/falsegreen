"""Create the dev/test split once: stratified by repo, fixed seed, never overwritten (rule 3).

Run: `uv run python -m falsegreen.data.split [config]` (default config/split.yaml;
config/split_2.yaml adds the instances of six more repositories, D-038). Records a run in runs/.
"""

from __future__ import annotations

import random
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from falsegreen.data.leaderboard import plausible
from falsegreen.data.models import Instance
from falsegreen.data.swebench import load_instances
from falsegreen.runs import new_run, write_summary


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


def extend(
    eligible: Mapping[str, Iterable[str]],
    plan: Mapping[str, Mapping[str, int]],
    seed: int,
    n_pilot: int,
) -> dict[str, list[str]]:
    """Per repo: shuffle once, the first ids go to test, the next to dev. The order is kept, since
    a later cut keeps the first ids. The tooling pilot takes the first dev ids, or, for a repo
    without any, the ids after the selected ones."""
    parts: dict[str, list[str]] = {"dev": [], "test": [], "pilot": []}
    for repo, n in plan.items():
        ids = sorted(eligible[repo])
        random.Random(f"{seed}:{repo}").shuffle(ids)
        if len(ids) < n["test"] + max(n["dev"], n_pilot):
            raise ValueError(f"{repo}: only {len(ids)} eligible instances")
        parts["test"] += ids[: n["test"]]
        parts["dev"] += ids[n["test"] : n["test"] + n["dev"]]
        parts["pilot"] += ids[n["test"] : n["test"] + n_pilot]
    return parts


READABLE = {"dev": "dev_ids.txt", "dev_2": "dev_ids_2.txt", "pilot_2": "pilot_ids_2.txt"}


def dev_ids(root: Path = Path("data/splits"), part: str = "dev") -> list[str]:
    """The only split files any code outside falsegreen/eval/final.py may read."""
    ids = (root / READABLE[part]).read_text("utf-8").split()
    return cut(ids, load_cut(root), "dev") if part == "dev_2" else ids


def load_cut(root: Path = Path("data/splits")) -> dict[str, dict[str, int]]:
    """How many instances per repository and part are used (pre-registration, 2026-12-17)."""
    keep: dict[str, dict[str, int]] = yaml.safe_load((root / "cut_2.yaml").read_text("utf-8"))
    return keep


def cut(ids: Sequence[str], keep: Mapping[str, Mapping[str, int]], part: str) -> list[str]:
    """The first ids of each repository, in the drawn order."""
    used: Counter[str] = Counter()
    out = []
    for iid in ids:
        repo = iid.rsplit("-", 1)[0].replace("__", "/")
        if used[repo] < keep[repo][part]:
            used[repo] += 1
            out.append(iid)
    if short := [r for r, n in keep.items() if used[r] != n[part]]:
        raise ValueError(f"fewer ids than the cut keeps: {short}")
    return out


def write_extension(cfg: dict[str, Any], out: Path) -> None:
    by_repo = select(load_instances(Path(cfg["dataset"])), cfg["plan"])
    pool = plausible(Path(cfg["experiments"]), [i for ids in by_repo.values() for i in ids])
    eligible = {r: [i for i in ids if pool[i]] for r, ids in by_repo.items()}
    parts = extend(eligible, cfg["plan"], cfg["seed"], cfg["n_pilot"])
    run_dir = new_run(cfg, cfg["seed"])
    for part, ids in parts.items():
        with (out / f"{part}_ids_2.txt").open("x", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(ids) + "\n")
    counts = {
        r: {"all": len(by_repo[r]), "eligible": len(eligible[r]), **n}
        for r, n in cfg["plan"].items()
    }
    write_summary(run_dir, {**{p: len(ids) for p, ids in parts.items()}, "by_repo": counts})
    print(run_dir, counts)


def main(config_path: Path = Path("config/split.yaml"), out: Path = Path("data/splits")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    if "plan" in cfg:
        write_extension(cfg, out)
        return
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
    main(*map(Path, sys.argv[1:2]))
