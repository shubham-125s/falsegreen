import pytest

from assay import demo


def test_the_demo_shows_a_wrong_passing_patch_ranked_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo.main()
    out = capsys.readouterr().out
    assert "Ground truth: WRONG" in out
    assert "Assay stages 1-2   P(wrong) = 0.909   rank 1 of 293" in out
