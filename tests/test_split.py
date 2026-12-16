from __future__ import annotations

import random
from pathlib import Path

import pytest

from assay.data.models import Instance
from assay.data.split import dev_ids, extend, select, split_ids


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
    (tmp_path / "dev_ids_2.txt").write_text("b-9\na-1\n", "utf-8")
    assert dev_ids(tmp_path, "dev_2") == ["b-9", "a-1"]  # in the drawn order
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
