from pathlib import Path

from falsegreen.eval.numbers import found, missing


def test_a_number_matches_at_its_shown_precision_and_as_a_percentage() -> None:
    assert found("0.333", {0.33312})
    assert found("+0.298", {0.29844})
    assert found("98.33%", {0.9833333})
    assert found("2,000", {2000.0})
    assert not found("0.334", {0.33312})


def test_numbers_are_looked_up_in_the_runs_their_section_cites(tmp_path: Path) -> None:
    run = tmp_path / "runs" / "20261224T063428Z-40bb20"
    run.mkdir(parents=True)
    (run / "summary.json").write_text('{"pr_auc": 0.333}', "utf-8")
    doc = (
        "# R\n\n## A\nPR-AUC 0.333, 0.5 (`runs/20261224T063428Z-40bb20`, D-061, M7, 2026-12-24).\n"
    )
    assert missing(doc, tmp_path) == [("## A", "0.5")]
