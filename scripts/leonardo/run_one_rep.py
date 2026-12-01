#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import importlib
import os
import sys
from pathlib import Path

RUNNERS = {
    "RQ1": ("run_rq1_experiments", "campaign_grid"),
    "RQ2": ("run_rq2_experiments", "campaign"),
    "RQ3": ("run_rq3_experiments", "campaign"),
    "RQ4": ("run_rq4_experiments", "build_campaign_rows"),
}
ROOT = Path(__file__).resolve().parents[2]


def validate_affinity():
    cpus = sorted(os.sched_getaffinity(0))
    cores = set()
    for cpu in cpus:
        topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        socket = (topology / "physical_package_id").read_text().strip()
        core = (topology / "core_id").read_text().strip()
        cores.add((socket, core))
    if len(cpus) != 2 or len(cores) != 2 or len({socket for socket, _ in cores}) != 1:
        raise RuntimeError(f"Expected two physical CPU cores on the same socket, got {cpus}")


def select_rows(rows, rq, rep, shard, shards, base_seed):
    selected = [row for row in rows if int(row["rep"]) == rep]
    if rq == "RQ3":
        keys = ("item_spawning_time", "malicious_ratio", "fail_prob", "msg_loss_prob")
        conditions = {}
        for row in selected:
            key = tuple(row[k] for k in keys)
            index = conditions.setdefault(key, len(conditions) + 1)
            row["seed"] = base_seed + index * 1000 + rep
    seeds = {seed: i for i, seed in enumerate(dict.fromkeys(row["seed"] for row in selected))}
    return [row for row in selected if seeds[row["seed"]] % shards == shard]


def key(row, rep):
    return int(row["seed"]), int(row.get("rep", rep)), row.get("architecture", "dynamic-adaptation")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sandbox", required=True, type=Path)
    parser.add_argument("--rq", required=True, choices=RUNNERS)
    parser.add_argument("--rep", required=True, type=int, choices=range(1, 11))
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--weight", type=float, default=0.5)
    parser.add_argument("--local", action="store_true")
    options = parser.parse_args()
    paper_dir = options.sandbox / "Paper Results"
    sys.path[:0] = [str(paper_dir), str(ROOT)]
    module_name, builder_name = RUNNERS[options.rq]
    module = importlib.import_module(module_name)
    original_builder = getattr(module, builder_name)
    forwarded = ["--repetitions", "10", "--workers", str(options.workers), "--fail-fast"]
    if options.rq in ("RQ1", "RQ4"):
        forwarded += ["--machine-label", "leonardo"]
    if options.rq == "RQ2":
        forwarded += ["--bandit-objective", "weighted", "--bandit-completion-weight", str(options.weight)]
    if options.rq == "RQ3":
        forwarded += ["--no-reuse-rq1"]
    if options.rq == "RQ4":
        forwarded += ["--extended-sweep"]
    if options.test:
        forwarded += ["--sim-days", "1"]
        if options.rq != "RQ2":
            forwarded += ["--limit", "2" if options.rq == "RQ4" else "4"]
    sys.argv = [module_name, *forwarded]
    args = module.parse_args()
    limit = args.limit
    args.limit = None
    selected = select_rows(original_builder(args), options.rq, options.rep, options.shard,
                           options.shards, args.base_seed)
    if options.pilot:
        if options.test:
            parser.error("--pilot requires the full simulation horizon")
        groups = list(dict.fromkeys(row["seed"] for row in selected))
        if groups:
            fraction = options.shard / max(1, options.shards - 1)
            seed = groups[round(fraction * (len(groups) - 1))]
            selected = [row for row in selected if row["seed"] == seed]
    if limit:
        selected = selected[:limit]
    if not selected:
        return
    setattr(module, builder_name, lambda _: selected)
    if not options.local:
        validate_affinity()
    if options.rq == "RQ4":
        fingerprint = module.configuration_hash

        def portable_hash(cfg, workers):
            hardware = {k: v for k, v in cfg["MACHINE_METADATA"].items() if k != "machine_node"}
            return fingerprint({**cfg, "MACHINE_METADATA": hardware}, workers)

        module.configuration_hash = portable_hash
    local_output = os.environ.get("COORDINATE_LOCAL_OUTPUT")
    if local_output:
        local = Path(local_output)
        if options.rq == "RQ1":
            module.RAW_LOGS_DIR = local / "raw_logs"
            module.CONFIGS_DIR = local / "configs"
        else:
            original_dirs = module.ensure_result_dirs
            module.ensure_result_dirs = lambda _: original_dirs(local)
    module.run_campaign(args)
    path = paper_dir / options.rq / "runs.csv"
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = [key(row, options.rep) for row in selected]
    actual = [key(row, options.rep) for row in rows if row["status"] == "ok"]
    if len(actual) != len(expected) or set(actual) != set(expected):
        raise RuntimeError(f"Incomplete result file {path}: {len(actual)} ok, expected {len(expected)}")


if __name__ == "__main__":
    main()
