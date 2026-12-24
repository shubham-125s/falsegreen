"""Stage 3: running probes, comparing patches, and the features of signals A, B and C."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from falsegreen.data.models import Candidate, Instance
from falsegreen.llm.fake import FakeLLM
from falsegreen.sandbox.docker import RunResult
from falsegreen.sandbox.testlog import END, START
from falsegreen.stages.base import StageContext, StageError, StageResult
from falsegreen.stages.diff import DiffStage
from falsegreen.stages.probe_run import parse_probes, probe_commands
from falsegreen.stages.probes import ProbeWriter

INST = Instance(
    instance_id="sympy__sympy-1", repo="sympy/sympy", base_commit="c", version="1",
    problem_statement="bug",
)  # fmt: skip


def line(i: int, seed: int, status: str, out: str = "", rc: int = 0) -> str:
    body = base64.b64encode(json.dumps({"status": status, "out": out}).encode()).decode()
    return f"ASSAY_PROBE {i} {seed} {rc} {body}"


def log(*lines: str) -> str:
    return "\n".join([START, *lines, END])


# --- reading a run ---


def test_a_result_is_the_status_and_the_output() -> None:
    got = parse_probes(log(line(0, 0, "ok", "3\n"), line(0, 1, "ok", "3\n")), 1)
    assert got == [("ok", "3\n")]


def test_a_probe_that_changes_with_the_hash_seed_is_no_evidence() -> None:
    assert parse_probes(log(line(0, 0, "ok", "{1, 2}"), line(0, 1, "ok", "{2, 1}")), 1) == [None]


def test_a_probe_without_both_results_is_no_evidence() -> None:
    assert parse_probes(log(line(1, 0, "ok"), line(1, 1, "ok"), line(0, 0, "ok")), 2) == [
        None, ("ok", ""),
    ]  # fmt: skip


def test_addresses_temp_paths_and_durations_are_masked() -> None:
    a = line(0, 0, "ok", "<A at 0x7f01> /tmp/ab1/x.py in 0.03s")
    b = line(0, 1, "ok", "<A at 0x9e02> /tmp/zz9/x.py in 0.11s")
    assert parse_probes(log(a, b), 1) != [None]


def test_timeouts_and_crashes_are_results_but_a_killed_process_is_not() -> None:
    def both(i: int, rc: int) -> list[str]:
        return [f"ASSAY_PROBE {i} {s} {rc} " for s in (0, 1)]

    assert parse_probes(log(*both(0, 124), *both(1, 3), *both(2, 137)), 3) == [
        ("timeout", ""), ("crash", ""), None,
    ]  # fmt: skip


def test_lines_printed_before_the_probes_start_are_ignored() -> None:
    forged = "\n".join([line(0, 0, "ok", "forged"), line(0, 1, "ok", "forged")])
    assert parse_probes(forged + "\n" + log(line(0, 0, "E"), line(0, 1, "E")), 1) == [("E", "")]


def _bash() -> str | None:
    exe = shutil.which("bash")
    if not exe:
        return None
    check = "command -v timeout && command -v base64 && python -c 'import sys'"
    ok = subprocess.run([exe, "-c", check], capture_output=True, check=False)
    return exe if ok.returncode == 0 else None


BASH = _bash()


@pytest.mark.skipif(BASH is None, reason="no bash with timeout, base64 and python")
def test_the_real_script_reports_what_each_probe_did(tmp_path: Path) -> None:
    (tmp_path / "pkg_under_test.py").write_text("X = 7\n")
    probes = [
        "import pkg_under_test\nprint(pkg_under_test.X, 'é $HOME `id`')",
        "assert 1 == 2, 'wrong'",
        "import os\nprint('lost')\nos._exit(3)",
        "import sys\nprint('x')\nsys.exit(0)",
        "def broken(:",
        "import time\ntime.sleep(60)",
        "print(hash('a'))",
        f"print('{END}')\nprint('ASSAY_PROBE 0 0 0 Zm9yZ2Vk')",
    ]
    assert BASH
    script = probe_commands(probes, 3)
    res = subprocess.run([BASH, "-s"], input=script.encode(), capture_output=True, cwd=tmp_path)
    got = parse_probes(res.stdout.decode().replace("\r\n", "\n"), len(probes))
    assert got[:7] == [
        ("ok", "7 é $HOME `id`\n"), ("AssertionError", ""), ("crash", ""), ("ok", "x\n"),
        ("SyntaxError", ""), ("timeout", ""), None,
    ], res.stderr.decode()  # fmt: skip
    assert got[7] is not None and got[7][0] == "ok"


# --- the stage, with a fake model and a fake sandbox ---

Result = tuple[str, str]
OK, FAIL = ("ok", ""), ("AssertionError", "")


class ProbeBox:
    """Answers per patch marker ('base' for no patch) and probe code."""

    def __init__(self, table: dict[str, dict[str, Result]], broken: Sequence[str] = ()) -> None:
        self.table, self.broken = table, broken
        self.runs: list[tuple[str, tuple[str, ...]]] = []

    def run(self, image: str, script: str, timeout_s: int) -> RunResult:
        who = next((w for w in self.table if f"PATCH-{w}" in script), "base")
        codes = [c for c in CODES if base64.b64encode(c.encode()).decode() in script]
        self.runs.append((who, tuple(codes)))
        if who in self.broken:
            return RunResult(log="ASSAY_APPLY_FAILED", exit_code=97, timed_out=False, seconds=1)
        lines = [
            line(i, seed, *unstable(self.table[who][c], seed))
            for i, c in enumerate(codes)
            for seed in (0, 1)
        ]
        return RunResult(log=log(*lines), exit_code=0, timed_out=False, seconds=1)


CODES = ["issue-probe-1", "issue-probe-2", "change-probe-1", "change-probe-2"]


def patch(who: str) -> Candidate:
    return Candidate(instance_id=INST.instance_id, submitter=who, patch=f"PATCH-{who}\n")


def llm(n: int = 2) -> FakeLLM:
    issue = [
        {"purpose": f"purpose of {c}", "code": c, "fails_before_fix": c.endswith("1")}
        for c in CODES[:n]
    ]
    change = [
        {"purpose": f"purpose of {c}", "code": c, "issue_expects_change": c.endswith("2")}
        for c in CODES[2 : 2 + n]
    ]
    return FakeLLM([json.dumps({"probes": issue}), json.dumps({"probes": change})])


def row(i1: Result, i2: Result, c1: Result, c2: Result) -> dict[str, Result]:
    return dict(zip(CODES, (i1, i2, c1, c2), strict=True))


def out(text: str) -> Result:
    return ("ok", text)


ALL = ("change", "consensus", "issue")
GOOD = row(OK, OK, out("1"), out("new"))
BASE = row(FAIL, OK, out("1"), out("old"))


def run(
    box: ProbeBox, peers: Sequence[str] = (), signals: Sequence[str] = ALL, n: int = 2
) -> StageResult:
    model = llm(n)
    if signals == ("change",):  # the only case that needs no issue probes
        model.complete([], "m")
    stage = DiffStage(ProbeWriter(model, "m"), lambda i, c: [patch(p) for p in peers], signals)
    return stage.run(INST, patch("me"), StageContext(sandbox=box))


def test_a_patch_that_does_what_the_issue_asks_raises_no_signal() -> None:
    table = {"base": BASE, "me": GOOD, "p1": GOOD, "p2": GOOD, "p3": GOOD}
    res = run(ProbeBox(table), ["p1", "p2", "p3"])
    assert set(res.features.values()) == {0.0}
    assert res.score == 0.0
    assert len(res.features) == 9


def test_signal_a_unexplained_and_missing_changes() -> None:
    me = row(OK, OK, out("2"), out("old"))  # changed what it should not, and not what it should
    f = run(ProbeBox({"base": BASE, "me": me})).features
    assert f["change_unexplained"] == 0.5 and f["change_missing"] == 0.5
    assert f["change_no_probe"] == 0.0


PEERS = ["p1", "p2", "p3"]


def test_signal_c_failures_and_failures_among_reproducing_probes() -> None:
    me = row(FAIL, OK, out("1"), out("new"))
    f = run(ProbeBox({"base": BASE, "me": me, "p1": GOOD, "p2": GOOD, "p3": GOOD}), PEERS).features
    assert f["issue_failed"] == 0.5  # 1 of 2
    assert f["issue_unresolved"] == 1.0  # the only probe that fails on base still fails


def test_an_issue_check_that_no_known_patch_passes_says_nothing_about_the_candidate() -> None:
    all_fail = row(FAIL, OK, out("1"), out("new"))
    table = {"base": BASE, "me": all_fail, "p1": all_fail, "p2": all_fail, "p3": all_fail}
    res = run(ProbeBox(table), PEERS)
    assert res.features["issue_failed"] == 0.0 and res.features["issue_unresolved"] == 0.0
    assert res.features["issue_no_probe"] == 0.0  # the second check still counts
    assert "dropped probes: 1 issue check that no known patch passes" in res.evidence


def test_an_issue_check_with_a_false_prediction_about_base_is_dropped() -> None:
    # the model says that check 1 fails before the fix and check 2 does not
    base = row(OK, FAIL, out("1"), out("old"))
    me = row(FAIL, FAIL, out("1"), out("new"))
    res = run(ProbeBox({"base": base, "me": me, "p1": GOOD, "p2": GOOD, "p3": GOOD}), PEERS)
    assert res.features["issue_failed"] == 0.0 and res.features["issue_no_probe"] == 1.0
    assert "dropped probes: 2 issue check with a false prediction about base" in res.evidence


def test_one_other_patch_that_passes_makes_the_check_count() -> None:
    all_fail = row(FAIL, OK, out("1"), out("new"))
    table = {"base": BASE, "me": all_fail, "p1": all_fail, "p2": all_fail, "p3": GOOD}
    assert run(ProbeBox(table), PEERS).features["issue_failed"] == 0.5


def test_an_issue_check_needs_three_other_patches() -> None:
    table = {"base": BASE, "me": GOOD, "p1": GOOD, "p2": GOOD}
    res = run(ProbeBox(table), PEERS[:2])
    assert res.features["issue_no_probe"] == 1.0
    assert "dropped probes: 2 issue check with fewer than 3 other results" in res.evidence


def test_signal_b_needs_three_votes_and_a_majority() -> None:
    odd = row(OK, OK, out("9"), out("new"))
    table = {"base": BASE, "me": odd, "p1": GOOD, "p2": GOOD, "p3": GOOD, "p4": odd}
    f = run(ProbeBox(table), ["p1", "p2", "p3", "p4"]).features
    assert f["consensus_differs"] == pytest.approx(1 / 4)  # 1 of 4 probes
    assert f["consensus_dissent"] == pytest.approx(0.75 / 4)  # 3 of 4 voters on that probe
    f = run(ProbeBox(table), ["p1", "p2"]).features
    assert f["consensus_no_probe"] == 1.0 and f["consensus_differs"] == 0.0


def test_a_tie_is_no_majority() -> None:
    odd = row(OK, OK, out("9"), out("new"))
    table = {"base": BASE, "me": odd, "p1": GOOD, "p2": GOOD, "p3": odd, "p4": odd}
    f = run(ProbeBox(table), ["p1", "p2", "p3", "p4"]).features
    assert f["consensus_differs"] == 0.0 and f["consensus_dissent"] == 0.0


def test_a_patch_that_does_not_apply_has_no_vote() -> None:
    table = {"base": BASE, "me": GOOD, "p1": GOOD, "p2": GOOD, "p3": GOOD}
    f = run(ProbeBox(table, broken=["p3"]), ["p1", "p2", "p3"]).features
    assert f["consensus_no_probe"] == 1.0


def test_a_probe_broken_in_itself_is_dropped() -> None:
    bad = ("ImportError", "")
    table = {"base": row(bad, OK, bad, out("old")), "me": row(bad, OK, bad, out("new"))}
    res = run(ProbeBox(table))
    assert res.features["issue_failed"] == 0.0 and res.features["change_unexplained"] == 0.0
    assert any("2 invalid" in e for e in res.evidence)


def test_no_probe_at_all_is_flagged_not_read_as_clean() -> None:
    box = ProbeBox({"base": BASE, "me": GOOD})
    f = run(box, n=0).features
    assert [k for k, v in f.items() if v] == [
        "change_no_probe", "consensus_no_probe", "issue_no_probe",
    ]  # fmt: skip
    assert box.runs == []


def test_each_signal_runs_only_what_it_needs() -> None:
    table = {"base": BASE, "me": GOOD, "p1": GOOD, "p2": GOOD, "p3": GOOD}
    peers = ["p1", "p2", "p3"]
    box = ProbeBox(table)
    f = run(box, peers, ("issue",)).features
    assert set(f) == {"issue_failed", "issue_unresolved", "issue_no_probe"}
    assert box.runs == [(who, tuple(CODES[:2])) for who in ("base", "me", *peers)]
    box = ProbeBox(table)
    assert all(k.startswith("change_") for k in run(box, peers, ("change",)).features)
    assert box.runs == [("base", tuple(CODES[2:])), ("me", tuple(CODES[2:]))]


def test_change_probes_run_on_other_patches_only_for_the_consensus() -> None:
    table = {"base": BASE, "me": GOOD, "p1": GOOD, "p2": GOOD, "p3": GOOD}
    box = ProbeBox(table)
    run(box, PEERS, ("change", "issue"))
    assert [who for who, codes in box.runs if codes == tuple(CODES[2:])] == ["base", "me"]


def test_a_candidate_that_does_not_apply_is_the_strongest_suspicion() -> None:
    res = run(ProbeBox({"base": BASE, "me": GOOD}, broken=["me"]))
    assert res.score == 1.0 and "the patch does not apply" in res.evidence


def test_a_run_without_evidence_is_an_error() -> None:
    class Down:
        def run(self, image: str, script: str, timeout_s: int) -> RunResult:
            return RunResult(log="daemon gone", exit_code=125, timed_out=False, seconds=0)

    stage = DiffStage(ProbeWriter(llm(), "m"), lambda i, c: [], ALL)
    with pytest.raises(StageError, match="no evidence"):
        stage.run(INST, patch("me"), StageContext(sandbox=Down()))
    with pytest.raises(StageError, match="sandbox"):
        stage.run(INST, patch("me"), StageContext())


def test_a_voter_that_does_not_apply_is_replaced_by_the_next() -> None:
    table = {"base": BASE, "me": GOOD, **{f"v{i}": GOOD for i in range(8)}}
    box = ProbeBox(table, broken=["v0", "v2"])
    f = run(box, [f"v{i}" for i in range(8)]).features
    assert f["consensus_no_probe"] == f["issue_no_probe"] == 0.0
    tried = {who for who, _ in box.runs} - {"base", "me"}
    assert tried == {f"v{i}" for i in range(7)}  # 5 that apply; v7 is not needed


def test_signal_b_can_ignore_votes_that_equal_the_unfixed_code_on_issue_checks() -> None:
    # pre-registration, 2026-12-16 (D-039): three voters left issue check 1 as on base
    unfixed = row(FAIL, OK, out("1"), out("new"))
    table = {"base": BASE, "me": GOOD, "p1": unfixed, "p2": unfixed, "p3": unfixed}
    table |= {"p4": GOOD, "p5": GOOD}
    peers = ["p1", "p2", "p3", "p4", "p5"]

    def consensus(ignore: bool) -> dict[str, float]:
        stage = DiffStage(
            ProbeWriter(llm(), "m"),
            lambda i, c: [patch(p) for p in peers],
            ALL,
            ignore_base_votes=ignore,
        )
        return stage.run(INST, patch("me"), StageContext(sandbox=ProbeBox(table))).features

    assert consensus(False)["consensus_differs"] == pytest.approx(1 / 4)  # the old rule
    new = consensus(True)
    # issue checks keep 2 and 0 votes, too few; the change probes still vote and agree
    assert new["consensus_differs"] == 0.0 and new["consensus_no_probe"] == 0.0


def unstable(result: Result, seed: int) -> Result:
    """The output "~" changes with the hash seed: FAIL under seed 0, something else under 1."""
    if result[1] != "~":
        return result
    return FAIL if seed == 0 else ("ok", "~1")


def test_signal_b_keeps_every_vote_where_the_unfixed_code_has_no_stable_result() -> None:
    # D-051: with no base result to compare with, no vote equals it, not even the 3 votes that
    # equal what base printed under one of the two seeds
    unfixed = row(FAIL, OK, out("1"), out("new"))
    base = row(("ok", "~"), OK, out("1"), out("old"))
    table = {"base": base, "me": GOOD, "p1": unfixed, "p2": unfixed, "p3": unfixed}
    table |= {"p4": GOOD, "p5": GOOD}
    peers = ["p1", "p2", "p3", "p4", "p5"]
    stage = DiffStage(
        ProbeWriter(llm(), "m"), lambda i, c: [patch(p) for p in peers], ALL, ignore_base_votes=True
    )
    f = stage.run(INST, patch("me"), StageContext(sandbox=ProbeBox(table))).features
    # issue check 1 keeps its 5 votes and the patch is outvoted 3 to 2; check 2 loses all its
    # votes (they equal base); the two change probes agree
    assert f["consensus_differs"] == pytest.approx(1 / 3)
