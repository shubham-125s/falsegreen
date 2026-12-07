from __future__ import annotations

from pathlib import Path

from assay.data.models import Instance
from assay.data.split import dev_ids, select, split_ids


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
