from __future__ import annotations

import argparse
import fcntl
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SOURCE = SCRIPTS.parents[1]


def work_groups(mode, rq1, rq3):
    return {"rq1": int(rq1), "timed": int(rq3), "aux": 4 if mode == "test" else 8}


def task_steps(kind, rep, shard, shards, test):
    common = ["--rep", str(rep), "--workers", "1"]
    if test:
        common.append("--test")
    shard_flags = ["--shard", str(shard), "--shards", str(shards)]
    if kind == "rq1":
        return [("RQ1", "rq1", [*common, *shard_flags])]
    if kind == "aux":
        if shard < 3:
            weight = (0.0, 0.5, 1.0)[shard]
            return [("RQ2", f"rq2-w{weight}", [*common, "--weight", str(weight)])]
        profile = ("reference", "short", "long", "mild", "severe")[shard - 3]
        return [("FAULTS", f"faults-{profile}", ["--profile", profile])]
    # RQ4 runs the scalability sweep (workload, fleet and topology size) and is
    # split across the same shards as RQ3, so every timed job stays short.
    return [("RQ3", "rq3", [*common, *shard_flags]), ("RQ4", "rq4", [*common, *shard_flags])]


def node_signature():
    output = subprocess.check_output(["lscpu", "-J"], text=True)
    fields = {r["field"].rstrip(":"): r["data"] for r in json.loads(output)["lscpu"]}
    names = ("Architecture", "Model name", "Socket(s)", "Core(s) per socket",
             "Thread(s) per core", "CPU family", "Model", "Stepping")
    signature = {key: fields[key] for key in names}
    if (signature["Architecture"] != "x86_64" or "8480+" not in signature["Model name"]
            or signature["Socket(s)"] != "2" or signature["Core(s) per socket"] != "56"):
        raise RuntimeError(f"Unexpected DCGP hardware: {signature}")
    signature["kernel"] = platform.release()
    signature["python"] = platform.python_version()
    return signature


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=("rq1", "timed", "aux"))
    p.add_argument("reps", type=int)
    p.add_argument("index", type=int)
    p.add_argument("--local", action="store_true")
    args = p.parse_args()
    root = Path(os.environ["CAMPAIGN_ROOT"])
    mode, rq1, rq3 = (root / "layout").read_text().split()
    if (mode, args.reps) not in {("test", 2), ("full", 10)}:
        raise RuntimeError("Unexpected repetition count for prepared campaign")
    shards = work_groups(mode, rq1, rq3)[args.kind]
    rep, shard = divmod(args.index, shards)
    rep += 1
    if not 1 <= rep <= args.reps:
        raise RuntimeError("Invalid array index")
    task = root / "tasks" / args.kind / f"{args.index:04d}"
    task.mkdir(parents=True, exist_ok=True)
    lock = (task / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    done = task / "done.json"
    if done.is_file():
        return
    signature = {"local_test": True} if args.local else node_signature()
    checkpoint = task / "signature.json"
    if checkpoint.exists() and json.loads(checkpoint.read_text()) != signature:
        raise RuntimeError(f"Resume would mix hardware or software signatures in {task}")
    checkpoint.write_text(json.dumps(signature))
    test = mode == "test"
    results = []
    for rq, name, flags in task_steps(args.kind, rep, shard, shards, test):
        sandbox = task / name
        sandbox.mkdir(exist_ok=True)
        if rq == "FAULTS":
            command = [str(SCRIPTS / "fault_windows.py"), str(sandbox), str(rep), *flags]
            if test:
                command.append("--test")
            result_dir = sandbox
        else:
            paper = sandbox / "Paper Results"
            shutil.copytree(SOURCE / "Paper Results", paper, dirs_exist_ok=True)
            for filename in ("sim", "spec2.rtlola"):
                link = sandbox / filename
                if not link.is_symlink():
                    link.symlink_to(SOURCE / filename)
            command = [str(SCRIPTS / "run_one_rep.py"), "--sandbox", str(sandbox), "--rq", rq, *flags]
            result_dir = paper / rq
        environment = dict(os.environ)
        if args.local:
            command.append("--local")
        print(f"{args.kind}: rep={rep} shard={shard} {name}", flush=True)
        with tempfile.TemporaryDirectory(prefix="coordinate-run-") as scratch:
            environment["COORDINATE_LOCAL_OUTPUT"] = scratch
            subprocess.run([sys.executable, *command], cwd=sandbox, env=environment, check=True)
        if (result_dir / "runs.csv").is_file():
            results.append((rq, str(result_dir.relative_to(root))))
    temporary = task / "done.tmp"
    temporary.write_text(json.dumps({
        "rep": rep, "shard": shard, "kind": args.kind, "node": platform.node(),
        "signature": signature, "results": results,
    }, indent=2))
    temporary.replace(done)


if __name__ == "__main__":
    main()
