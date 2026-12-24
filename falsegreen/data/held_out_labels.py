"""Label the held-out instances of the M7 run (pre-registration, 2026-12-16 and 2026-12-17).

Run: `uv run python -m falsegreen.data.held_out_labels config/labels_held_out.yaml`. The instances
are the old held-out list and the new one after the cut (cut_2.yaml), labelled by the same rules as
dev: K = 3, same seed, label rule, extended test set and time limits. An instance that drops out
is counted, not replaced.

Blind: before the M7 run only the number of pairs per status may be looked at, so the summary
and the output show no label and no share of wrong patches. The label table is written for the
M7 run (falsegreen/eval/final.py) and must not be opened before it.

Besides falsegreen/eval/final.py this is the only code that reads a held-out list
(tests/test_leakage.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from falsegreen.data import pilot
from falsegreen.data.split import cut, load_cut

SPLITS = Path("data/splits")


def held_out_ids(root: Path = SPLITS) -> list[str]:
    """The old held-out list, then the new one cut to its first ids per repository."""
    old = (root / "test_ids.txt").read_text("utf-8").split()
    new = (root / "test_ids_2.txt").read_text("utf-8").split()
    return old + cut(new, load_cut(root), "test")


def main(config_path: Path) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    if cfg.get("instances") or cfg.get("n_instances"):
        raise ValueError("the held-out set is labelled whole: no instance may be left out")
    pilot.label(cfg, held_out_ids(), blind=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
