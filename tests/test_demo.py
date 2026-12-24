import pytest

from falsegreen import demo


def test_the_demo_shows_a_wrong_passing_patch_ranked_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo.main()
    out = capsys.readouterr().out
    assert "Ground truth: WRONG" in out
    assert "falsegreen stages 1-2   P(wrong) = 0.909   rank 1 of 293" in out
    assert "tests that newly fail: 54 in 4 test files" in out  # not just the 20 listed
