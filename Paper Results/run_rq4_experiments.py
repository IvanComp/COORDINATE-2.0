#!/usr/bin/env python3
"""
RQ4 runner: practical scalability limits of COORDINATE 2.0.

RQ4 focuses on execution time, memory usage, event throughput, and trace size as
simulation duration, fleet size, and workload increase. Each run is executed in
an isolated Python subprocess so peak RSS can be measured per simulation.

Default campaign per hardware profile:
    Extended one-factor-at-a-time sweeps of workload, fleet size, and topology
    size across the four coordination mechanisms.

Run examples:
    python "Paper Results/run_rq4_experiments.py" --dry-run
    nohup python "Paper Results/run_rq4_experiments.py" > "Paper Results/RQ4/rq4.log" 2>&1 &

Resume behavior:
    Completed runs are detected from RQ4/runs.csv.
    Re-launching with more repetitions skips completed repetitions and runs only
    missing or previously failed ones. Use --force to intentionally re-run all.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
from pathlib import Path
from tempfile import TemporaryFile
from typing import Any

import psutil

from paper_experiment_utils import (
    BASE_CONFIG,
    COORD_TO_ARCH,
    PAPER_ROOT,
    PROJECT_ROOT,
    build_extended_daily_phases,
    cleanup_transient_artifacts,
    config_with_paths,
    ensure_rtlola_available,
    ensure_result_dirs,
    expiration_metadata,
    EXTENDED_ITEM_SPAWNING_TIMES,
    EXTENDED_NOMINAL_FAIL_PROB,
    EXTENDED_NOMINAL_MSG_LOSS,
    EXTENDED_NOMINAL_ROOMS,
    EXTENDED_NOMINAL_ROBOTS,
    EXTENDED_NOMINAL_SPAWN,
    EXTENDED_NOMINAL_TOPOLOGY,
    EXTENDED_ROBOT_COUNTS,
    EXTENDED_ROOM_COUNTS,
    extended_scenario_updates,
    file_size_mb,
    malicious_count,
    metrics_with_trace_sizes,
    read_rows,
    safe_float,
    resolve_worker_count,
    write_json,
    write_rows,
)


RESULTS_ROOT = PAPER_ROOT / "RQ4"
RQ4_EXPERIMENT_PROFILE = "extended-wallclock-v3"
RSS_SAMPLE_INTERVAL_S = 0.02
RSS_MEASUREMENT = "sampled-process-tree-rss-v1"
# RQ4 compares two hardware profiles and two mechanisms on the nominal
# configuration of the paper. No parameter is swept: the only factors are the
# execution platform and the coordination mechanism.
DEFAULT_SIM_DAYS = [90]
NOMINAL_SIM_DAYS = 90
DEFAULT_COORD_LABELS = ["CE", "DA"]
SUBPROCESS_MARKER = "__RQ4_RESULT__"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run RQ4 scalability experiments.")
    parser.add_argument("--repetitions", type=int, default=10, help="Repetitions per configuration.")
    parser.add_argument(
        "--sim-days",
        default=None,
        help="Comma-separated simulation durations in days. Defaults to the full RQ4 duration set.",
    )
    parser.add_argument("--base-seed", type=int, default=20260604, help="Base random seed.")
    parser.add_argument("--fail-prob", type=float, default=EXTENDED_NOMINAL_FAIL_PROB, help="Baseline agent failure probability.")
    parser.add_argument("--msg-loss", type=float, default=EXTENDED_NOMINAL_MSG_LOSS, help="Baseline message loss probability.")
    parser.add_argument("--malicious-ratio", type=float, default=0.60, help="Malicious-agent ratio.")
    parser.add_argument(
        "--coord-labels",
        default=",".join(DEFAULT_COORD_LABELS),
        help="Comma-separated mechanisms to include.",
    )
    parser.add_argument(
        "--machine-label",
        default=None,
        help="Short label for the computer running this shard, e.g. mac or workstation.",
    )
    parser.add_argument("--shard-count", type=int, default=1, help="Number of machines/shards used for RQ4.")
    parser.add_argument("--shard-index", type=int, default=1, help="1-based index of the shard to run on this machine.")
    parser.add_argument("--quick", action="store_true", help="Small smoke campaign for checking the runner.")
    parser.add_argument("--dry-run", action="store_true", help="Print the campaign design without running simulations.")
    parser.add_argument("--force", action="store_true", help="Re-run even if the run is already marked ok in runs.csv.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N run instances.")
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Independent simulations in parallel; 0 automatically uses available CPUs (up to 6).",
    )
    parser.add_argument("--fail-fast", action="store_true", help="Stop immediately if a run fails.")
    parser.add_argument(
        "--extended-sweep",
        action="store_true",
        help="Sweep workload, fleet size and topology size around the nominal point "
             "(scalability design of the four-RQ paper) instead of running the nominal point only.",
    )
    return parser.parse_args()


def sanitize_label(value: str) -> str:
    label = re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip().lower()).strip("-_")
    return label or "machine"


def default_machine_label() -> str:
    """Label this host by hardware profile so the two profiles stay separable."""
    return "mac" if platform.system() == "Darwin" else "workstation"


def machine_label(args: argparse.Namespace) -> str:
    return sanitize_label(args.machine_label or default_machine_label())



def hardware_metadata(label: str) -> dict[str, Any]:
    return {
        "machine_label": label,
        "machine_node": platform.node(),
        "machine_system": platform.system(),
        "machine_release": platform.release(),
        "machine_platform": platform.platform(),
        "machine_processor": platform.processor(),
        "machine_cpu_count": os.cpu_count(),
        "python_version": platform.python_version(),
    }


def implementation_hash() -> str:
    files = [*sorted((PROJECT_ROOT / "sim").glob("*.py")), PROJECT_ROOT / "spec2.rtlola",
             Path(__file__), PAPER_ROOT / "paper_experiment_utils.py"]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def selected_coord_labels(args: argparse.Namespace) -> list[str]:
    labels = [label.strip().upper() for label in args.coord_labels.split(",") if label.strip()]
    unknown = [label for label in labels if label not in COORD_TO_ARCH]
    if unknown:
        raise ValueError(f"Unknown coordination labels: {', '.join(unknown)}")
    if not labels:
        raise ValueError("At least one coordination label is required.")
    return labels


def selected_sim_days(args: argparse.Namespace) -> list[int]:
    if args.sim_days is None:
        return DEFAULT_SIM_DAYS
    values = [value.strip() for value in args.sim_days.split(",") if value.strip()]
    if not values:
        raise ValueError("At least one simulation duration is required.")
    days = [int(value) for value in values]
    if any(day <= 0 for day in days):
        raise ValueError("Simulation durations must be positive integers.")
    return days


def validate_shard_args(args: argparse.Namespace) -> None:
    if args.shard_count < 1:
        raise ValueError("--shard-count must be >= 1")
    if args.shard_index < 1 or args.shard_index > args.shard_count:
        raise ValueError("--shard-index must be between 1 and --shard-count")


def build_campaign_rows(args: argparse.Namespace) -> list[dict[str, Any]]:
    if args.quick:
        conditions = [("nominal", 1, EXTENDED_NOMINAL_SPAWN, EXTENDED_NOMINAL_ROBOTS, EXTENDED_NOMINAL_ROOMS)]
        coord_labels = selected_coord_labels(args)
        repetitions = 1 if args.repetitions == 10 else args.repetitions
    else:
        conditions = []
        seen: dict[tuple, int] = {}

        def add_condition(slice_name, sim_days=NOMINAL_SIM_DAYS, item_spawn=EXTENDED_NOMINAL_SPAWN,
                          n_robots=EXTENDED_NOMINAL_ROBOTS, n_rooms=EXTENDED_NOMINAL_ROOMS):
            key = (sim_days, item_spawn, n_robots, n_rooms)
            if key in seen:
                index = seen[key]
                labels = conditions[index][0].split(",")
                labels += [name for name in slice_name.split(",") if name not in labels]
                conditions[index] = (",".join(labels), *key)
            else:
                seen[key] = len(conditions)
                conditions.append((slice_name, *key))

        # The nominal point is the value shared by the three extended sweeps, so
        # it carries their combined slice label and appears in every panel.
        for value in selected_sim_days(args):
            add_condition("workload,fleet,topology_size", sim_days=value)
            if getattr(args, "extended_sweep", False):
                for spawn in EXTENDED_ITEM_SPAWNING_TIMES:
                    add_condition("workload", sim_days=value, item_spawn=spawn)
                for robots in EXTENDED_ROBOT_COUNTS:
                    add_condition("fleet", sim_days=value, n_robots=robots)
                for rooms in EXTENDED_ROOM_COUNTS:
                    add_condition("topology_size", sim_days=value, n_rooms=rooms)
        coord_labels = selected_coord_labels(args)
        repetitions = args.repetitions

    rows: list[dict[str, Any]] = []
    combo_idx = 0
    label = machine_label(args)
    for (condition_idx, (analysis_slices, sim_days, item_spawn, n_robots, n_rooms)), coord_label in product(
        enumerate(conditions, start=1), coord_labels,
    ):
        combo_idx += 1
        for rep in range(1, repetitions + 1):
            rows.append({
                "combo_idx": combo_idx,
                "analysis_slices": analysis_slices,
                "rep": rep,
                "seed": args.base_seed + condition_idx * 1000 + rep,
                "machine_label": label,
                "coord_label": coord_label,
                "architecture": COORD_TO_ARCH[coord_label],
                "topology": f"{EXTENDED_NOMINAL_TOPOLOGY}{n_rooms}",
                "n_rooms": n_rooms,
                "sim_days": sim_days,
                "item_spawning_time": item_spawn,
                "n_robots": n_robots,
                "malicious_ratio": args.malicious_ratio,
                "n_malicious": malicious_count(n_robots, args.malicious_ratio),
                "fail_prob": args.fail_prob,
                "msg_loss_prob": args.msg_loss,
            })
    return rows


def shard_rows(rows: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    validate_shard_args(args)
    if args.shard_count == 1:
        return rows
    shard_offset = args.shard_index - 1
    return [
        row
        for idx, row in enumerate(rows)
        if idx % args.shard_count == shard_offset
    ]


def campaign(args: argparse.Namespace) -> list[dict[str, Any]]:
    rows = shard_rows(build_campaign_rows(args), args)
    return rows[: args.limit] if args.limit else rows


def run_id(params: dict[str, Any], configuration_hash: str) -> str:
    return (
        f"{params['machine_label']}_c{params['combo_idx']:03d}_r{params['rep']:02d}_"
        f"{params['coord_label']}_{params['topology']}_days{params['sim_days']}_"
        f"spawn{params['item_spawning_time']}_bots{params['n_robots']}_{RQ4_EXPERIMENT_PROFILE}_{configuration_hash[:16]}"
    )


def configuration_hash(cfg: dict[str, Any], workers: int) -> str:
    output_fields = {"RESULTS_DIR", "SIMTIME_LOGFILE", "LOGFILE"}
    content = {
        "experiment_profile": RQ4_EXPERIMENT_PROFILE,
        "workers": workers,
        "rss_measurement": RSS_MEASUREMENT,
        "rss_sample_interval_s": RSS_SAMPLE_INTERVAL_S,
        "simulation": {key: value for key, value in cfg.items() if key not in output_fields},
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode("utf-8")).hexdigest()


def completed_configuration_hashes(rows: list[dict[str, Any]]) -> set[str]:
    return {
        row["configuration_sha256"] for row in rows
        if row.get("status") == "ok"
        and row.get("experiment_profile") == RQ4_EXPERIMENT_PROFILE
        and row.get("rss_measurement") == RSS_MEASUREMENT
        and safe_float(row.get("peak_process_tree_rss_mb")) > 0
        and row.get("configuration_sha256")
    }


def replace_row_by_configuration(rows: list[dict[str, Any]], row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        existing for existing in rows
        if existing.get("configuration_sha256") != row["configuration_sha256"]
    ] + [row]


def sample_process_tree(root: psutil.Process) -> tuple[int, int]:
    try:
        children = root.children(recursive=True)
        root_rss = root.memory_info().rss
    except psutil.NoSuchProcess:
        return 0, 0
    child_rss = 0
    for child in children:
        try:
            child_rss += child.memory_info().rss
        except psutil.NoSuchProcess:
            continue
    return root_rss + child_rss, child_rss


def run_subprocess(cfg_path: Path) -> dict[str, Any]:
    code = f"""
import json
import resource
import sys
from pathlib import Path
from sim import simulator

cfg_path = Path(sys.argv[1])
result = simulator.run_with_stats(str(cfg_path))
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if sys.platform == "darwin":
    max_rss_mb = rss / (1024 * 1024)
else:
    max_rss_mb = rss / 1024
print("{SUBPROCESS_MARKER}" + json.dumps({{
    "logfile": result.logfile,
    "wall_time_s": result.wall_time,
    "event_count": result.event_count,
    "max_rss_mb": max_rss_mb,
    "metrics": result.metrics,
}}))
"""
    peak_tree = 0
    peak_children = 0
    with TemporaryFile(mode="w+t", encoding="utf-8") as stdout, TemporaryFile(mode="w+t", encoding="utf-8") as stderr:
        with subprocess.Popen(
            [sys.executable, "-c", code, str(cfg_path)],
            cwd=str(PROJECT_ROOT),
            stdout=stdout,
            stderr=stderr,
        ) as proc:
            try:
                root = psutil.Process(proc.pid)
            except psutil.NoSuchProcess:
                root = None
            while root is not None and proc.poll() is None:
                tree_rss, child_rss = sample_process_tree(root)
                peak_tree = max(peak_tree, tree_rss)
                peak_children = max(peak_children, child_rss)
                time.sleep(RSS_SAMPLE_INTERVAL_S)
            returncode = proc.wait()
        stdout.seek(0)
        stderr.seek(0)
        stdout_text, stderr_text = stdout.read(), stderr.read()
    if returncode != 0:
        tail = "\n".join((stdout_text + "\n" + stderr_text).splitlines()[-30:])
        raise RuntimeError(f"subprocess failed with code {returncode}\n{tail}")

    result_lines = [line for line in stdout_text.splitlines() if line.startswith(SUBPROCESS_MARKER)]
    if not result_lines:
        tail = "\n".join(stdout_text.splitlines()[-30:])
        raise RuntimeError(f"subprocess completed but no result marker was found\n{tail}")
    result = json.loads(result_lines[-1].removeprefix(SUBPROCESS_MARKER))
    result.update(
        peak_process_tree_rss_mb=max(peak_tree / (1024 * 1024), result["max_rss_mb"]),
        peak_child_rss_mb=peak_children / (1024 * 1024),
        rss_measurement=RSS_MEASUREMENT,
    )
    return result


def execute_rq4_job(job: dict[str, Any]) -> dict[str, Any]:
    """Run one RSS-measured simulation; campaign CSVs are written by the parent."""
    try:
        logfile = Path(job["logfile"])
        if logfile.exists() and not job["force"]:
            logfile.unlink()
        subprocess_metrics = run_subprocess(Path(job["config_path"]))
        metrics = metrics_with_trace_sizes(Path(subprocess_metrics["logfile"]), subprocess_metrics.pop("metrics"))
        return {"status": "ok", "error": "", "subprocess_metrics": subprocess_metrics, "metrics": metrics}
    except BaseException as exc:
        return {"status": "error", "error": str(exc) or exc.__class__.__name__,
                "subprocess_metrics": {"wall_time_s": math.nan, "event_count": math.nan,
                                       "max_rss_mb": math.nan}, "metrics": {}}


def run_campaign(args: argparse.Namespace) -> None:
    args.workers = resolve_worker_count(args.workers)
    label = machine_label(args)
    hardware = hardware_metadata(label)
    hardware["implementation_sha256"] = implementation_hash()
    coord_labels = selected_coord_labels(args)
    monitor_metadata = {}
    if not args.dry_run and "DA" in coord_labels:
        rtlola_binary = ensure_rtlola_available()
        rtlola_version = subprocess.check_output([rtlola_binary, "--version"], text=True).strip()
        with open(rtlola_binary, "rb") as executable:
            binary_hash = hashlib.file_digest(executable, "sha256").hexdigest()
        monitor_metadata = {
            "RTLOLA_BINARY_PATH": rtlola_binary,
            "RQ4_RTLOLA_VERSION": rtlola_version,
            "RQ4_RTLOLA_BINARY_SHA256": binary_hash,
        }
        print(f"[preflight] RTLola binary: {rtlola_binary}")
    all_combos = build_campaign_rows(args)
    shard_combos = shard_rows(all_combos, args)
    combos = shard_combos[: args.limit] if args.limit else shard_combos
    design = {
        "research_question": "RQ4",
        "experiment_profile": RQ4_EXPERIMENT_PROFILE,
        "repetitions": args.repetitions,
        "total_runs": len(combos),
        "workers": args.workers,
        "full_campaign_runs": len(all_combos),
        "shard_runs_before_limit": len(shard_combos),
        "machine_label": label,
        "machine_metadata": hardware,
        "shard_count": args.shard_count,
        "shard_index": args.shard_index,
        "sim_days": [1] if args.quick else selected_sim_days(args),
        "item_spawning_times": [EXTENDED_NOMINAL_SPAWN] if args.quick else EXTENDED_ITEM_SPAWNING_TIMES,
        "n_robots": [EXTENDED_NOMINAL_ROBOTS] if args.quick else EXTENDED_ROBOT_COUNTS,
        "n_rooms": [EXTENDED_NOMINAL_ROOMS] if args.quick else EXTENDED_ROOM_COUNTS,
        "coordination_mechanisms": coord_labels,
        "malicious_ratio": args.malicious_ratio,
        "fail_prob": args.fail_prob,
        "msg_loss": args.msg_loss,
        "daily_operating_profile": "triangular severity and recovery",
        "expiration_time": expiration_metadata({
            **BASE_CONFIG,
            **extended_scenario_updates(
                topology_type=EXTENDED_NOMINAL_TOPOLOGY,
                n_rooms=EXTENDED_NOMINAL_ROOMS,
                n_robots=EXTENDED_NOMINAL_ROBOTS,
                n_malicious=malicious_count(EXTENDED_NOMINAL_ROBOTS, args.malicious_ratio),
                item_spawning_time=EXTENDED_NOMINAL_SPAWN,
                fail_prob=args.fail_prob,
                msg_loss_prob=args.msg_loss,
            ),
        }),
        "rss_measurement": RSS_MEASUREMENT,
        "rss_sample_interval_s": RSS_SAMPLE_INTERVAL_S,
        "purpose": "Measure execution time, process-tree peak RSS, event throughput, and trace size.",
    }
    print("=" * 80)
    print("RQ4 SCALABILITY CAMPAIGN")
    print("=" * 80)
    print(design)
    print("=" * 80)

    if args.dry_run:
        print("Dry run only. No simulations launched.")
        return

    raw_logs_dir, configs_dir = ensure_result_dirs(RESULTS_ROOT)
    machine_raw_logs_dir = raw_logs_dir / label
    machine_configs_dir = configs_dir / label
    machine_raw_logs_dir.mkdir(parents=True, exist_ok=True)
    machine_configs_dir.mkdir(parents=True, exist_ok=True)

    rows = read_rows(RESULTS_ROOT / "runs.csv")
    errors = read_rows(RESULTS_ROOT / "errors.csv")
    completed = completed_configuration_hashes(rows)
    started_at = time.time()

    jobs: list[dict[str, Any]] = []
    for idx, params in enumerate(combos, start=1):
        phases = build_extended_daily_phases(
            sim_days=params["sim_days"],
            base_fail_prob=params["fail_prob"],
            base_msg_loss=params["msg_loss_prob"],
            n_robots=params["n_robots"],
            n_malicious=params["n_malicious"],
            item_spawning_time=params["item_spawning_time"],
        )
        cfg = config_with_paths(
            results_root=RESULTS_ROOT,
            logfile=machine_raw_logs_dir / "simulation_log.csv",
            architecture=params["architecture"],
            seed=params["seed"],
            sim_days=params["sim_days"],
            updates={
                **extended_scenario_updates(
                    topology_type=EXTENDED_NOMINAL_TOPOLOGY,
                    n_rooms=params["n_rooms"],
                    n_robots=params["n_robots"],
                    n_malicious=params["n_malicious"],
                    item_spawning_time=params["item_spawning_time"],
                    fail_prob=params["fail_prob"],
                    msg_loss_prob=params["msg_loss_prob"],
                ),
                "MACHINE_LABEL": label,
                "MACHINE_METADATA": hardware,
                **(monitor_metadata if params["coord_label"] == "DA" else {}),
            },
            phases=phases,
        )
        digest = configuration_hash(cfg, args.workers)
        rid = run_id(params, digest)
        if digest in completed and not args.force:
            print(f"[{idx}/{len(combos)}] {rid} already completed; skipping", flush=True)
            continue

        run_dir = machine_raw_logs_dir / rid
        run_dir.mkdir(parents=True, exist_ok=True)
        logfile = run_dir / "simulation_log.csv"
        cfg_path = machine_configs_dir / f"{rid}.json"
        cfg.update(RESULTS_DIR=str(run_dir), LOGFILE=str(logfile), SIMTIME_LOGFILE=str(run_dir / "sim_time.csv"))
        write_json(cfg_path, cfg)

        had_previous_error = any(error.get("run_id") == rid for error in errors)
        errors = [error for error in errors if error.get("run_id") != rid]
        if had_previous_error and logfile.exists() and not args.force:
            print("  previous error found; removing stale log and re-running", flush=True)
            logfile.unlink()

        jobs.append({"idx": idx, "run_id": rid, "params": params, "cfg": cfg,
                     "config_path": str(cfg_path), "logfile": str(logfile), "force": args.force,
                     "configuration_sha256": digest})

    def persist_result(job: dict[str, Any], result: dict[str, Any], completed_count: int) -> None:
        nonlocal rows, errors
        params = job["params"]
        cfg = job["cfg"]
        rid = job["run_id"]
        logfile = Path(job["logfile"])
        cfg_path = Path(job["config_path"])
        status = result["status"]
        error_message = result["error"]
        subprocess_metrics = result["subprocess_metrics"]
        metrics = result["metrics"]
        if status == "error":
            errors.append({**params, "run_id": rid, "config_path": str(cfg_path),
                           "logfile": str(logfile), "error": error_message})
            print(f"[{completed_count}/{len(jobs)}] {rid} ERROR: {error_message}", flush=True)
        else:
            print(f"[{completed_count}/{len(jobs)}] {rid} completed", flush=True)

        wall_time = safe_float(subprocess_metrics.get("wall_time_s"))
        event_count = safe_float(subprocess_metrics.get("event_count"))
        row = {
            "run_id": rid,
            "experiment_profile": RQ4_EXPERIMENT_PROFILE,
            "analysis_slices": params["analysis_slices"],
            "status": status,
            "error": error_message,
            "config_path": str(cfg_path),
            "logfile": str(logfile),
            "machine_label": label,
            "shard_count": args.shard_count,
            "shard_index": args.shard_index,
            **hardware,
            "coord_label": params["coord_label"],
            "architecture": params["architecture"],
            "rep": params["rep"],
            "seed": params["seed"],
            "sim_days": params["sim_days"],
            "topology": params["topology"],
            "n_rooms": params["n_rooms"],
            "item_spawning_time": params["item_spawning_time"],
            "n_robots": params["n_robots"],
            "malicious_ratio": params["malicious_ratio"],
            "n_malicious": params["n_malicious"],
            "fail_prob": params["fail_prob"],
            "msg_loss_prob": params["msg_loss_prob"],
            **expiration_metadata(cfg),
            "wall_time_s": wall_time,
            "event_count": event_count,
            "events_per_wall_s": event_count / wall_time if wall_time and not math.isnan(wall_time) else math.nan,
            "max_rss_mb": subprocess_metrics.get("max_rss_mb"),
            "peak_process_tree_rss_mb": subprocess_metrics.get("peak_process_tree_rss_mb"),
            "peak_child_rss_mb": subprocess_metrics.get("peak_child_rss_mb"),
            "rss_measurement": subprocess_metrics.get("rss_measurement"),
            "rss_sample_interval_s": RSS_SAMPLE_INTERVAL_S,
            "rtlola_version": cfg.get("RQ4_RTLOLA_VERSION"),
            "rtlola_binary_sha256": cfg.get("RQ4_RTLOLA_BINARY_SHA256"),
            "configuration_sha256": job["configuration_sha256"],
            "workers": args.workers,
            "config_size_kb": cfg_path.stat().st_size / 1024 if cfg_path.exists() else 0.0,
            "total_output_size_mb": file_size_mb(logfile)
            + file_size_mb(logfile.with_name(logfile.stem + "_overhead.csv")),
            **metrics,
        }
        rows = replace_row_by_configuration(rows, row)

        write_rows(RESULTS_ROOT / "runs.csv", rows)
        if errors:
            write_rows(RESULTS_ROOT / "errors.csv", errors)

    print(f"Launching {len(jobs)} runs with {min(args.workers, len(jobs)) if jobs else 0} worker processes.", flush=True)
    if not jobs:
        print("No pending runs.", flush=True)
    elif args.workers == 1:
        for completed_count, job in enumerate(jobs, start=1):
            result = execute_rq4_job(job)
            persist_result(job, result, completed_count)
            if result["status"] == "error" and args.fail_fast:
                raise RuntimeError(result["error"])
    else:
        with ProcessPoolExecutor(max_workers=min(args.workers, len(jobs))) as executor:
            future_to_job = {executor.submit(execute_rq4_job, job): job for job in jobs}
            for completed_count, future in enumerate(as_completed(future_to_job), start=1):
                job = future_to_job[future]
                result = future.result()
                persist_result(job, result, completed_count)
                if result["status"] == "error" and args.fail_fast:
                    for pending in future_to_job:
                        pending.cancel()
                    raise RuntimeError(result["error"])

    cleanup_transient_artifacts(RESULTS_ROOT)

    print("=" * 80)
    print(f"RQ4 campaign completed in {time.time() - started_at:.2f}s wall-clock.")
    print(f"Run-level CSV:   {RESULTS_ROOT / 'runs.csv'}")
    print("=" * 80)


if __name__ == "__main__":
    run_campaign(parse_args())
