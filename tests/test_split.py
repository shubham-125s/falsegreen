from __future__ import annotations

import random
from pathlib import Path

import pytest
import yaml

from falsegreen.data.models import Instance
from falsegreen.data.split import cut, dev_ids, extend, load_cut, select, split_ids


def _inst(iid: str, repo: str) -> Instance:
    return Instance(instance_id=iid, repo=repo, base_commit="c", version="1", problem_statement="p")


def test_select_keeps_only_chosen_repos() -> None:
    insts = [_inst("a-1", "o/a"), _inst("b-1", "o/b"), _inst("a-2", "o/a")]
    assert select(insts, ["o/a"]) == {"o/a": ["a-1", "a-2"]}


def test_split_is_stratified_disjoint_and_deterministic() -> None:
    by_repo = {"o/a": [f"a-{i}" for i in range(10)], "o/b": [f"b-{i}" for i in range(4)]}
    dev, test = split_ids(by_repo, test_frac=0.5, seed=7)
    assert not set(dev) & set(test)
    assert set(dev) | set(test) == {i for ids in by_repo.values() for i in ids}
    assert sum(i.startswith("a-") for i in test) == 5
    assert sum(i.startswith("b-") for i in test) == 2
    assert (dev, test) == split_ids(by_repo, test_frac=0.5, seed=7)
    assert test != split_ids(by_repo, test_frac=0.5, seed=8)[1]


def test_dev_ids_reads_only_the_dev_file(tmp_path: Path) -> None:
    (tmp_path / "dev_ids.txt").write_text("a-1\nb-2\n", "utf-8")
    assert dev_ids(tmp_path) == ["a-1", "b-2"]


def test_only_dev_parts_can_be_read(tmp_path: Path) -> None:
    (tmp_path / "dev_ids_2.txt").write_text("o__b-9\no__b-1\no__b-4\n", "utf-8")
    with pytest.raises(FileNotFoundError):  # never the uncut list by accident
        dev_ids(tmp_path, "dev_2")
    (tmp_path / "cut_2.yaml").write_text("o/b: {dev: 2, test: 0}\n", "utf-8")
    assert dev_ids(tmp_path, "dev_2") == ["o__b-9", "o__b-1"]  # in the drawn order
    with pytest.raises(KeyError):
        dev_ids(tmp_path, "test_2")


ELIGIBLE = {"o/a": [f"a-{i}" for i in range(12)], "o/b": [f"b-{i}" for i in range(9)]}
PLAN = {"o/a": {"dev": 4, "test": 6}, "o/b": {"dev": 0, "test": 5}}


def test_extension_draws_test_first_then_dev_then_spare_pilot_instances() -> None:
    parts = extend(ELIGIBLE, PLAN, seed=7, n_pilot=2)
    order = sorted(ELIGIBLE["o/a"])
    random.Random("7:o/a").shuffle(order)
    assert parts["test"][:6] == order[:6] and parts["dev"] == order[6:10]
    assert parts["pilot"][:2] == parts["dev"][:2]  # a repository with dev instances uses them
    spare = parts["pilot"][2:]  # unseen repository: instances that belong to neither set
    assert len(spare) == 2 and not set(spare) & {*parts["test"], *parts["dev"]}
    assert len(parts["test"]) == 11 and not set(parts["test"]) & set(parts["dev"])


def test_extension_ignores_the_order_of_its_input() -> None:
    backwards = {r: ids[::-1] for r, ids in ELIGIBLE.items()}
    assert extend(backwards, PLAN, 7, 2) == extend(ELIGIBLE, PLAN, 7, 2)


def test_extension_needs_enough_eligible_instances() -> None:
    with pytest.raises(ValueError, match="o/b"):
        extend({**ELIGIBLE, "o/b": ["b-1"]}, PLAN, 7, 2)


def test_the_cut_keeps_the_first_ids_of_each_repository() -> None:
    ids = ["o__a-9", "o__a-1", "o__a-5", "o__b-3", "o__b-2"]
    keep = {"o/a": {"dev": 2}, "o/b": {"dev": 1}}
    assert cut(ids, keep, "dev") == ["o__a-9", "o__a-1", "o__b-3"]
    with pytest.raises(ValueError, match="o/b"):  # a longer list than was drawn
        cut(ids, {"o/a": {"dev": 2}, "o/b": {"dev": 3}}, "dev")
    with pytest.raises(KeyError):  # a repository the cut does not name
        cut(ids, {"o/a": {"dev": 2}}, "dev")


def test_the_committed_cut_is_60_percent_rounded_down() -> None:
    plan = yaml.safe_load(Path("config/split_2.yaml").read_text("utf-8"))["plan"]
    want = {r: {part: n * 60 // 100 for part, n in row.items()} for r, row in plan.items()}
    assert load_cut() == want
    assert sum(r["dev"] for r in want.values()) == 28 == len(dev_ids(part="dev_2"))
    assert sum(r["test"] for r in want.values()) == 58
