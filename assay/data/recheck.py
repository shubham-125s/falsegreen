"""Uncached gold runs of E, one at a time, to see whether e_mode depends on the machine (D-021).

Run: `uv run python -m assay.data.recheck`. Label code: it reads gold data, so no verifier may
import it. It changes no label; it only records the times.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import yaml

from assay.data import labels as lab
from assay.data.swebench import load_gold, load_instances
from assay.runs import new_run, write_summary
from assay.sandbox.docker import DockerSandbox, with_patch
from assay.sandbox.testlog import executed


def main(config_path: Path = Path("config/e_mode_recheck.yaml")) -> None:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    dataset = Path(cfg["dataset"])
    golds = load_gold(dataset)
    insts = {i.instance_id: i for i in load_instances(dataset)}
    run_dir = new_run(cfg, cfg["seed"])
    docker = DockerSandbox(docker=cfg["docker"], memory=cfg["memory"], cpus=cfg["cpus"])
    modes = {}
    with (run_dir / "outputs" / "gold_runs.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["instance_id", "seconds", "timed_out", "evidence"])
        for iid in cfg["instances"]:
            g = golds[iid]
            script = lab.build_script(
                g.eval_script,
                g.test_patch,
                insts[iid].base_commit,
                extended=True,
                repo=insts[iid].repo,
            )
            res = docker.run(g.image, with_patch(g.patch, script), cfg["timeout_s"])
            w.writerow([iid, round(res.seconds, 1), res.timed_out, executed(res)])
            f.flush()
            modes[iid] = "official" if res.timed_out else "extended"
            print(iid, round(res.seconds, 1), modes[iid], executed(res), flush=True)
    write_summary(run_dir, {"e_mode_on_this_machine": modes, "harness": docker.fingerprint})
    print(run_dir, flush=True)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
