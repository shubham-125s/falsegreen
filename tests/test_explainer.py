import json

from falsegreen import explainer


def test_the_video_data_and_the_hero_are_built_from_the_committed_runs() -> None:
    d = explainer.build()
    rerun = "rerun: uv run python -m falsegreen.explainer"
    assert json.loads(explainer.DATA.read_text("utf-8")) == d, rerun
    assert explainer.HERO.read_text("utf-8") == explainer.hero(d), rerun


def test_the_ranks_and_counts_are_consistent() -> None:
    d = explainer.build()
    ranks = sorted(s["rank"] for s in d["squares"])
    assert ranks == list(range(1, d["patches"] + 1))
    assert sum(s["wrong"] for s in d["squares"]) == d["wrong"]
    caught = sum(s["wrong"] and s["rank"] <= d["flagged"] for s in d["squares"])
    assert caught == d["caught"] == d["wrong"] - d["missed"]
    assert d["false_alarms"] == d["flagged"] - d["caught"]
    # "tests pass" (B0) gives every patch one score, so it cannot rank them
    assert d["b0_distinct_scores"] == 1
    f = d["focus"]
    assert f["wrong"] and f["tests_listed"] <= f["tests_broken"]


def test_the_hero_shows_the_final_sorted_frame_without_motion() -> None:
    svg = explainer.HERO.read_text("utf-8")
    assert "prefers-reduced-motion:reduce" in svg
    assert len(svg.encode()) < 500_000
    assert "<script" not in svg and "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
