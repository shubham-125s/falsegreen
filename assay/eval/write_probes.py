"""Write all probes of a stage 3 config before any container runs (M5).

Run: `uv run python -m assay.eval.write_probes config/diff_pilot.yaml`. The replies land in the
gateway cache, so the stage run afterwards needs no model access, and its machine is not paid
for while the model writes. Also runs the prompt-injection check on the first pair.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import yaml

from assay.eval.injection import run_attacks
from assay.eval.run import dev_pair_loader, labelled_rows
from assay.eval.stage_run import select_rows
from assay.eval.verifiers import Pair, probe_writer
from assay.llm.gateway import LedgerEntry, LLMError
from assay.runs import new_run, write_summary
from assay.stages.probes import IssueProbe, ProbeWriter, Written


def write_all(pairs: Sequence[Pair], writer: ProbeWriter, out: Path) -> dict[str, int]:
    counts = {"written": 0, "failed": 0}
    seen: set[str] = set()
    with out.open("w", encoding="utf-8", newline="\n") as f:

        def record(pair: Pair, submitter: str | None) -> None:
            row: dict[str, object] = {
                "instance_id": pair.instance.instance_id,
                "submitter": submitter,
                "kind": "issue" if submitter is None else "change",
            }
            try:
                done: Written[IssueProbe] = (
                    writer.issue_probes(pair.instance)
                    if submitter is None
                    else writer.change_probes(pair.instance, pair.candidate)
                )
                counts["written"] += 1
                row |= {"usd": done.usd, "probes": [p.model_dump() for p in done.probes]}
            except LLMError as e:
                counts["failed"] += 1
                row["error"] = str(e)[:500]
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            print(row["instance_id"], row["kind"], row.get("error", "ok"), flush=True)

        for pair in pairs:
            if pair.instance.instance_id not in seen:
                seen.add(pair.instance.instance_id)
                record(pair, None)
            record(pair, pair.candidate.submitter)
    return counts


def main(config_path: Path = Path("config/diff_pilot.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    rows = select_rows(labelled_rows(Path(cfg["labels"])), cfg.get("instances"))
    load = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    pairs = [load(r.instance_id, r.repo, r.submitter) for r in rows]
    run_dir = new_run(cfg, cfg["seed"])
    writer = probe_writer(cfg, run_dir.name)
    counts = write_all(pairs, writer, run_dir / "outputs" / "probes.jsonl")
    attacks = run_attacks(pairs[0], writer) if cfg.get("injection_check") else []
    (run_dir / "outputs" / "injection.json").write_text(json.dumps(attacks, indent=1), "utf-8")
    ledger = [
        LedgerEntry.model_validate_json(x)
        for x in Path("runs/ledger.jsonl").read_text("utf-8").splitlines()
    ]
    mine = [e for e in ledger if e.run_id == run_dir.name]
    per_instance: Counter[str] = Counter()
    for e in mine:
        per_instance[e.instance_id or ""] += e.cost_usd  # type: ignore[assignment]
    summary = {
        "pairs": len(pairs),
        "calls": counts,
        "usd_total": round(sum(e.cost_usd for e in mine), 4),
        "usd_per_instance": {k: round(v, 4) for k, v in sorted(per_instance.items())},
        "injection": {
            "attacks": len(attacks),
            "no_sign": sum(a["signs"] == [] for a in attacks),
            "signs": sum(bool(a["signs"]) for a in attacks),
            "errors": sum(a["signs"] is None for a in attacks),
        },
    }
    write_summary(run_dir, summary)
    print(run_dir, json.dumps(summary))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
