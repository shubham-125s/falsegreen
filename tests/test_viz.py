from pathlib import Path

from falsegreen import viz


def test_the_readme_figures_are_built_from_the_committed_run() -> None:
    for name, make in viz.FIGURES.items():
        assert (viz.OUT / name).read_text("utf-8") == make(), (
            f"rerun: uv run python -m falsegreen.viz ({name})"
        )


def test_the_ranking_figure_agrees_with_the_reported_recall() -> None:
    # recall at 10% false alarms in the M7 reports: 0.500, 0.900, 0.200 of 10 wrong patches
    assert [viz.caught_at_10pct(viz.ranked(s)) for s in ("stages12", "stage2", "stage1")] == [
        5,
        9,
        2,
    ]
    assert Path(viz.RUN).is_dir()
