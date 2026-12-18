"""The labelling job for the held-out instances of M7 (pre-registration, 2026-12-16)."""

from __future__ import annotations

from pathlib import Path

import pytest

from assay.data.held_out_labels import held_out_ids, main
from assay.data.split import dev_ids


def test_the_held_out_list_is_the_old_one_and_the_cut_new_one() -> None:
    ids = held_out_ids()
    assert len(ids) == 55 + 58 and len(set(ids)) == len(ids)  # cut_2.yaml: 58 new ones
    seen = set(dev_ids()) | set(dev_ids(part="dev_2")) | set(dev_ids(part="pilot_2"))
    assert not seen & set(ids)


def test_only_the_held_out_job_joins_the_readers_of_the_held_out_list() -> None:
    from tests.test_leakage import ALLOWED

    assert Path("assay/data/held_out_labels.py") in ALLOWED and len(ALLOWED) == 3


@pytest.mark.parametrize("key", ["instances", "n_instances"])
def test_no_held_out_instance_may_be_left_out(tmp_path: Path, key: str) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(f"{key}: [x]\n" if key == "instances" else f"{key}: 3\n", "utf-8")
    with pytest.raises(ValueError, match="labelled whole"):
        main(cfg)
