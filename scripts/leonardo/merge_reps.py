from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import shutil
from collections import defaultdict
from itertools import chain
from pathlib import Path

from job import work_groups


def open_csv(path, mode):
    opener = gzip.open if path.suffix == ".gz" else open
    return opener(path, mode + "t", encoding="utf-8", newline="")


def merge_file(paths, target):
    columns = {}
    for path in paths:
        with open_csv(path, "r") as stream:
            columns.update(dict.fromkeys(csv.DictReader(stream).fieldnames or ()))
    if not columns:
        return
    temp = target.with_name(".tmp-" + target.name)
    with open_csv(temp, "w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(columns))
        writer.writeheader()
        for path in paths:
            with open_csv(path, "r") as source:
                writer.writerows(csv.DictReader(source))
    temp.replace(target)


def validate_runs(path, reps, rq):
    with path.open(newline="") as source:
        rows = list(csv.DictReader(source))
    keys = defaultdict(dict)
    for row in rows:
        if row["status"] != "ok":
            raise RuntimeError(f"Failed run in {path}: {row}")
        rep, seed = int(row["rep"]), int(row["seed"])
        objective = row.get("bandit_completion_weight", "") if rq == "RQ2" else ""
        key = (seed - rep, row.get("architecture") or row["coord_label"], row.get("profile", ""), objective)
        if rep in keys[key]:
            raise RuntimeError(f"Duplicate repetition in {path}: {key}, {rep}")
        keys[key][rep] = seed
    if not keys or any(set(entries) != set(range(1, reps + 1)) for entries in keys.values()):
        raise RuntimeError(f"Incomplete seed coverage: {path}")
    return len(rows)


def fault_summary(directory):
    groups = defaultdict(list)
    with (directory / "runs.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            groups[(row["profile"], row["arm"])].append(row)
    summary = []
    for (profile, arm), rows in groups.items():
        created = sum(int(r["created"]) for r in rows)
        delivered = sum(int(r["delivered"]) for r in rows)
        scores = {}
        for metric, weight in (
            ("relative_latency_s", "delivered"),
            ("within_5min_pct", "complete_followup"),
            ("within_10min_pct", "complete_followup"),
            ("elapsed_until_delivery_or_deadline_s", "complete_followup"),
        ):
            scores[metric] = sum(float(r[metric]) * int(r[weight]) for r in rows) / sum(
                int(r[weight]) for r in rows
            )
        summary.append({"profile": profile, "arm": arm, "repetitions": len(rows),
                        "created": created, "delivered": delivered,
                        "delivery_pct": 100 * delivered / created, **scores})
    with (directory / "summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repetitions", type=int)
    args = parser.parse_args()
    root = Path(os.environ["CAMPAIGN_ROOT"])
    mode, rq1, rq3 = (root / "layout").read_text().split()
    files = defaultdict(lambda: defaultdict(list))
    manifests = []
    for kind, count in work_groups(mode, rq1, rq3).items():
        for i in range(args.repetitions * count):
            done = root / "tasks" / kind / f"{i:04d}" / "done.json"
            result = json.loads(done.read_text())
            manifests.append(result)
            for rq, directory in result["results"]:
                path = root / directory
                for file in chain(sorted(path.glob("*.csv")), sorted(path.glob("*.csv.gz"))):
                    files[rq][file.name].append(file)
    if len({json.dumps(r["signature"], sort_keys=True) for r in manifests}) != 1:
        raise RuntimeError("Different CPU or software signatures across campaign jobs")
    expected = ("RQ1", "RQ2", "RQ3", "RQ4", "FAULTS")
    if set(files) != set(expected):
        raise RuntimeError(f"Missing datasets: {set(expected) - set(files)}")
    merged = root / "merged"
    counts = {}
    for rq in expected:
        output = merged / rq
        output.mkdir(parents=True, exist_ok=True)
        for name, paths in files[rq].items():
            if name != "errors.csv":
                merge_file(paths, output / name)
        counts[rq] = validate_runs(output / "runs.csv", args.repetitions, rq)
    fault_summary(merged / "FAULTS")
    with (merged / "FAULTS" / "runs.csv").open(newline="") as source:
        workloads = defaultdict(set)
        for row in csv.DictReader(source):
            workloads[row["seed"]].add(row["workload_sha256"])
    if any(len(hashes) != 1 for hashes in workloads.values()):
        raise RuntimeError("Fault-window workload differs across profiles or mechanisms")
    for name in ("implementation.sha256", "python.freeze", "python.module", "layout", "git_revision.txt"):
        shutil.copy2(root / name, merged / name)
    (merged / "campaign_manifest.json").write_text(json.dumps({"counts": counts, "tasks": manifests}, indent=2))
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
