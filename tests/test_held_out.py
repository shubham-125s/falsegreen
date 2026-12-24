"""The labelling job for the held-out instances of M7 (pre-registration, 2026-12-16)."""

from __future__ import annotations

from pathlib import Path

import pytest

from falsegreen.data import pilot
from falsegreen.data.held_out_labels import held_out_ids, main
from falsegreen.data.split import dev_ids, load_cut


def test_the_held_out_list_is_the_old_one_and_the_first_new_ids_per_repo() -> None:
    root = Path("data/splits")
    old = (root / "test_ids.txt").read_text("utf-8").split()
    drawn = (root / "test_ids_2.txt").read_text("utf-8").split()  # in drawn order
    ids = held_out_ids()
    assert ids[: len(old)] == old and len(set(ids)) == len(ids)
    new = ids[len(old) :]
    keep = load_cut(root)
    for repo, n in keep.items():
        mine = [i for i in drawn if i.split("__")[0] == repo.split("/")[0]]
        assert [i for i in new if i in mine] == mine[: n["test"]], repo
    assert len(new) == sum(n["test"] for n in keep.values()) == 58
    seen = set(dev_ids()) | set(dev_ids(part="dev_2")) | set(dev_ids(part="pilot_2"))
    assert not seen & set(ids)


def test_the_job_always_labels_blind(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    got: list[bool] = []
    monkeypatch.setattr(pilot, "label", lambda cfg, ids, blind: got.append(blind))
    cfg = tmp_path / "c.yaml"
    cfg.write_text("output: held_out\n", "utf-8")
    main(cfg)
    assert got == [True]


@pytest.mark.parametrize("key", ["instances", "n_instances"])
def test_no_held_out_instance_may_be_left_out(tmp_path: Path, key: str) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(f"{key}: [x]\n" if key == "instances" else f"{key}: 3\n", "utf-8")
    with pytest.raises(ValueError, match="labelled whole"):
        main(cfg)
