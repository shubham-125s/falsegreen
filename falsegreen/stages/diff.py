"""Stage 3: differential testing (M5). Three signals, each can be switched off.

- change (A): does the patch change behaviour that the issue does not mention?
- consensus (B): does the patch behave differently from most other patches for the issue?
  The majority can be wrong; this is a hypothesis to measure, not a fact.
- issue (C): do checks written from the issue alone pass? A check counts only if the
  model predicted its result on base correctly and at least one
  known patch passes it: the model often writes wrong checks, and those fail on every patch.

Definitions are in docs/PREREGISTRATION.md, deviations log, 2026-12-16 (three entries).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence

from falsegreen.data.models import Candidate, Instance
from falsegreen.stages.base import StageContext, StageError, StageResult
from falsegreen.stages.probe_run import Observed, Result, observe
from falsegreen.stages.probes import ChangeProbe, IssueProbe, Probe, ProbeWriter

SIGNALS = ("change", "consensus", "issue")
MIN_VOTES = 3
_BROKEN = {"SyntaxError", "IndentationError", "ImportError", "ModuleNotFoundError", "NameError"}

# Other patches for the same instance, drawn without looking at their official result.
Peers = Callable[[Instance, Candidate], Sequence[Candidate]]


def _share(flags: Sequence[float]) -> float:
    return sum(flags) / len(flags) if flags else 0.0


class DiffStage:
    name = "diff"

    def __init__(
        self,
        writer: ProbeWriter,
        peers: Peers,
        signals: Sequence[str] = SIGNALS,
        probe_timeout_s: int = 60,
        voters: int = 5,
        ignore_base_votes: bool = False,
    ) -> None:
        if not signals or not set(signals) <= set(SIGNALS):
            raise ValueError(f"signals must be among {SIGNALS}, got {signals}")
        self.writer, self.peers, self.signals = writer, peers, tuple(signals)
        self.probe_timeout_s, self.voters = probe_timeout_s, voters
        # signal B, on issue checks, leaves out votes equal to the unfixed code (D-039)
        self.ignore_base_votes = ignore_base_votes

    def run(self, instance: Instance, candidate: Candidate, context: StageContext) -> StageResult:
        sandbox = context.sandbox
        if sandbox is None:
            raise StageError("stage 3 needs a sandbox")
        usd = replayed = seconds = 0.0
        # Issue and change probes run in separate containers: the issue probes are the same for
        # every patch of the instance, so their runs on base and on other patches are shared.
        batches: list[Sequence[Probe]] = []
        if {"issue", "consensus"} & set(self.signals):
            issue = self.writer.issue_probes(instance)
            batches.append(issue.probes)
            usd, replayed = usd + issue.usd, replayed + issue.replayed_usd
        if {"change", "consensus"} & set(self.signals):
            change = self.writer.change_probes(instance, candidate)
            batches.append(change.probes)
            usd, replayed = usd + change.usd, replayed + change.replayed_usd

        def look(patch: str | None, batch: Sequence[Probe]) -> Observed:
            nonlocal seconds
            codes = [p.code for p in batch]
            seen = observe(sandbox, instance, patch, codes, self.probe_timeout_s)
            seconds += seen.seconds
            return seen

        need_peers = {"issue", "consensus"} & set(self.signals)
        drawn = self.peers(instance, candidate) if need_peers else []
        rows: list[tuple[Probe, Result | None, Result | None, list[Result]]] = []
        dropped: Counter[str] = Counter()
        applied = True
        for batch in batches:
            if not batch:
                continue
            base, mine = look(None, batch), look(candidate.patch, batch)
            if not mine.applied:
                applied = False
                break
            shared = "consensus" in self.signals or not isinstance(batch[0], ChangeProbe)
            others: list[Observed] = []
            for peer in drawn if shared else []:
                if len(others) == self.voters:
                    break
                if (seen := look(peer.patch, batch)).applied:  # else the next one takes its place
                    others.append(seen)
            for i, probe in enumerate(batch):
                b, m = base.results[i], mine.results[i]
                if b and m and b[0] == m[0] and b[0] in _BROKEN:
                    dropped["invalid"] += 1
                    continue
                if b is None or m is None:
                    dropped["unstable on base or on the patch"] += 1
                rows.append((probe, b, m, [r for o in others if (r := o.results[i])]))
        if not applied:
            rows = []

        features: dict[str, float] = {}
        evidence: list[str] = [] if applied else ["the patch does not apply"]
        if "change" in self.signals:
            unexplained, missing = [], []
            for probe, b, m, _ in rows:
                if isinstance(probe, ChangeProbe) and b and m:
                    unexplained.append(float(b != m and not probe.issue_expects_change))
                    missing.append(float(b == m and probe.issue_expects_change))
                    if unexplained[-1]:
                        evidence.append(f"unexplained change: {probe.purpose}")
                    if missing[-1]:
                        evidence.append(f"expected change is missing: {probe.purpose}")
            features["change_unexplained"] = _share(unexplained)
            features["change_missing"] = _share(missing)
            features["change_no_probe"] = float(not unexplained)
        if "consensus" in self.signals:
            differs, dissent = [], []
            for probe, b, m, votes in rows:
                if self.ignore_base_votes and isinstance(probe, IssueProbe):
                    votes = [v for v in votes if v != b]
                if m is None or len(votes) < MIN_VOTES:
                    continue
                top, count = Counter(votes).most_common(1)[0]
                if 2 * count <= len(votes):
                    continue
                differs.append(float(m != top))
                dissent.append(_share([float(v != m) for v in votes]))
                if m != top:
                    evidence.append(
                        f"differs from the majority ({count} of {len(votes)}): {probe.purpose}"
                    )
            features["consensus_differs"] = _share(differs)
            features["consensus_dissent"] = _share(dissent)
            features["consensus_no_probe"] = float(not differs)
        if "issue" in self.signals:
            failed, unresolved = [], []
            for probe, b, m, others_saw in rows:
                if not isinstance(probe, IssueProbe) or b is None or m is None:
                    continue
                if probe.fails_before_fix != (b[0] != "ok"):
                    dropped["issue check with a false prediction about base"] += 1
                    continue
                if len(others_saw) < MIN_VOTES:
                    dropped[f"issue check with fewer than {MIN_VOTES} other results"] += 1
                    continue
                if all(r[0] != "ok" for r in (m, *others_saw)):
                    dropped["issue check that no known patch passes"] += 1
                    continue
                failed.append(float(m[0] != "ok"))
                if b[0] != "ok":
                    unresolved.append(failed[-1])
                if failed[-1]:
                    evidence.append(f"issue check fails ({m[0]}; base: {b[0]}): {probe.purpose}")
            features["issue_failed"] = _share(failed)
            features["issue_unresolved"] = _share(unresolved)
            features["issue_no_probe"] = float(not failed)
        evidence += [f"dropped probes: {n} {why}" for why, n in sorted(dropped.items())]
        suspicion = [v for k, v in features.items() if not k.endswith("_no_probe")]
        return StageResult(
            score=max(suspicion) if applied else 1.0,
            features=features,
            seconds=seconds,
            evidence=evidence,
            usd=usd,
            replayed_usd=replayed,
        )
