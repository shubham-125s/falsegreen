"""Time the full existing suite on one instance per repo, before any full run (M4).

Run: `uv run python -m assay.eval.suite_trial [config]`. For each repo: one run at the base
commit and one with a candidate patch. Writes per-file seconds and a summary to runs/<id>/.
Results are cached, so an interrupted trial resumes.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import yaml

from assay.eval.run import LabelRow, dev_pair_loader, labelled_rows
from assay.runs import new_run, write_summary
from assay.sandbox.cache import CachedSandbox
from assay.sandbox.docker import DockerSandbox, with_patch
from assay.stages.suite import (
    image_for,
    newly_failing,
    on_base,
    parse_suite,
    stable_passes,
    suite_executed,
    suite_script,
)


def newest_per_repo(rows: list[LabelRow]) -> list[LabelRow]:
    """The first labelled pair of each repo's highest-numbered instance."""
    best: dict[str, LabelRow] = {}
    for r in rows:
        number = int(r.instance_id.rsplit("-", 1)[1])
        if r.repo not in best or number > int(best[r.repo].instance_id.rsplit("-", 1)[1]):
            best[r.repo] = r
    return [best[repo] for repo in sorted(best)]


def main(config_path: Path = Path("config/suite_trial.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox(docker=cfg["docker"], memory=cfg["memory"], cpus=cfg["cpus"])
    sb = CachedSandbox(docker, Path(cfg["cache"]), docker.fingerprint, suite_executed)
    load = dev_pair_loader(Path(cfg["dataset"]), Path(cfg["experiments"]))
    summary = {}
    out = run_dir / "outputs" / "file_seconds.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["instance_id", "run", "file", "seconds", "lost"])
        for r in newest_per_repo(labelled_rows(Path(cfg["labels"]))):
            pair = load(r.instance_id, r.repo, r.submitter)
            image = image_for(r.instance_id)
            script = suite_script(pair.instance, cfg["file_timeout_s"], cfg["jobs"])
            row: dict[str, object] = {}
            runs = {}
            for name, text in (
                ("base", on_base(script) + "# base run 0\n"),
                ("patch", with_patch(pair.candidate.patch, script)),
            ):
                res = sb.run(image, text, cfg["timeout_s"])
                got = runs[name] = parse_suite(r.repo, res.log)
                for path, secs in sorted(got.file_seconds.items()):
                    w.writerow([r.instance_id, name, path, secs, path in got.lost])
                f.flush()
                statuses = [s for t in got.tests.values() for s in t.values()]
                row[name] = {
                    "evidence": suite_executed(res),
                    "seconds": round(res.seconds, 1),
                    "timed_out": res.timed_out,
                    "files_finished": len(got.tests),
                    "files_lost": len(got.lost),
                    "tests": len(statuses),
                    "passed": statuses.count("PASSED"),
                }
                print(r.instance_id, name, json.dumps(row[name]), flush=True)
                if not suite_executed(res):
                    print(res.log[-1500:], flush=True)
            bad = newly_failing(stable_passes([runs["base"]]), runs["patch"])
            row["unconfirmed_new_failures"] = sum(len(t) for t in bad.values())
            summary[r.instance_id] = row
    write_summary(run_dir, summary)
    print(run_dir)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
