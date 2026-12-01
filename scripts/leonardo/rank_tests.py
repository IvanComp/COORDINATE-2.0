from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Paper Results"))
from stats_analysis import CONFIG_KEYS, METRICS, holm

FAULT_METRICS = {
    "delivery_pct": 1,
    "relative_latency_s": -1,
    "within_5min_pct": 1,
    "within_10min_pct": 1,
    "elapsed_until_delivery_or_deadline_s": -1,
}


def paired_rank_p(x, y):
    differences = (x - y)[x != y]
    if not len(differences):
        return 1.0
    ranks = stats.rankdata(np.abs(differences))
    observed = abs(np.sign(differences) @ ranks)
    signs = np.array(list(itertools.product((-1, 1), repeat=len(ranks))))
    return float(np.mean(np.abs(signs @ ranks) >= observed))


def compare(df, suite, reps):
    group_columns = ["profile", "phase" if "phase" in df else "days"] if suite == "FAULTS" else [
        k for k in CONFIG_KEYS[suite]
        if k in df.columns and k not in ("bandit_completion_weight", "machine_node")
    ]
    for name in group_columns:
        if pd.api.types.is_float_dtype(df[name]):
            df[name] = df[name].round(9)
    metrics = FAULT_METRICS if suite == "FAULTS" else {
        metric: rule[0] for metric, rule in METRICS[suite].items()
    }
    if suite == "RQ2":
        df = df.assign(arm="DA weight " + df["bandit_completion_weight"].astype(float).map("{:g}".format))
    elif suite != "FAULTS":
        df = df.assign(arm=df["coord_label"])
    records = []
    for config, group in df.groupby(group_columns, dropna=False, sort=True):
        arms = sorted(group["arm"].unique())
        pairs = list(itertools.combinations(arms, 2)) if suite == "RQ2" else [
            ("DA", baseline) for baseline in arms if baseline != "DA" and "DA" in arms
        ]
        for x_label, y_label in pairs:
            x_rows = group[group["arm"] == x_label].set_index("seed", verify_integrity=True).sort_index()
            y_rows = group[group["arm"] == y_label].set_index("seed", verify_integrity=True).sort_index()
            if len(x_rows) != reps or len(y_rows) != reps or not x_rows.index.equals(y_rows.index):
                raise ValueError(f"Expected {reps} matched seeds for {suite} {config} {x_label}, {y_label}")
            for metric, direction in metrics.items():
                if metric not in group:
                    continue
                x = pd.to_numeric(x_rows[metric], errors="coerce").to_numpy(float)
                y = pd.to_numeric(y_rows[metric], errors="coerce").to_numpy(float)
                record = {
                    **dict(zip(group_columns, config)),
                    "metric": metric, "first": x_label, "second": y_label,
                    "n_first": int(np.isfinite(x).sum()), "n_second": int(np.isfinite(y).sum()),
                    "status": "ok",
                }
                records.append(record)
                if not (np.isfinite(x).all() and np.isfinite(y).all()):
                    record["status"] = "metric_missing_or_not_applicable"
                    continue
                combined = np.r_[x, y]
                method = "exact" if np.unique(combined).size == combined.size else "asymptotic"
                u = stats.mannwhitneyu(x, y, alternative="two-sided", method=method)
                a = float(u.statistic) / (len(x) * len(y))
                record.update(mann_whitney_u_first=float(u.statistic), mann_whitney_method=method,
                              p_mann_whitney=float(u.pvalue), a12_first_higher=a,
                              a12_first_preferred=a if direction > 0 else 1 - a if direction < 0 else np.nan,
                              p_paired_signed_rank=paired_rank_p(x, y))
    if not records:
        raise ValueError(f"No testable contrasts in {suite}")
    result = pd.DataFrame(records)
    for name in ("p_mann_whitney", "p_paired_signed_rank"):
        if name not in result:
            result[name] = np.nan
        for _, indices in result.groupby(["metric", "first", "second"]).groups.items():
            result.loc[indices, f"{name}_holm"] = holm(result.loc[indices, name].to_numpy(float))
    return result


def phase_rates(df):
    created = df["created"].where(df["created"].gt(0))
    delivered = df["delivered"].where(df["delivered"].gt(0))
    followed = df["complete_followup"].where(df["complete_followup"].gt(0))
    return df.assign(
        delivery_pct=100 * df["delivered"] / created,
        relative_latency_s=df["relative_latency_sum_s"] / delivered,
        within_5min_pct=100 * df["delivered_within_5min"] / followed,
        within_10min_pct=100 * df["delivered_within_10min"] / followed,
        elapsed_until_delivery_or_deadline_s=df["elapsed_until_delivery_or_deadline_sum_s"] / followed,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("suite", choices=("RQ1", "RQ2", "RQ3", "RQ4", "FAULTS"))
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reps", type=int, choices=(2, 10), default=10)
    parser.add_argument("--by-phase", action="store_true", help="Use FAULTS/by_phase.csv as input")
    args = parser.parse_args()
    if args.by_phase and args.suite != "FAULTS":
        parser.error("--by-phase requires the FAULTS suite")
    df = pd.read_csv(args.runs)
    if "status" in df and not df["status"].eq("ok").all():
        raise ValueError(f"Non-successful runs in {args.runs}")
    if args.by_phase:
        df = phase_rates(df)
    result = compare(df, args.suite, args.reps)
    args.output.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output / "rank_tests.csv", index=False)
    (args.output / "rank_tests_method.json").write_text(json.dumps({
        "repetitions": args.reps,
        "mann_whitney": "Two-sided U, sampled-run values. Exact without ties; asymptotic with tie correction otherwise. Treat as an unpaired sensitivity analysis because seeds are paired.",
        "a12": "U_first/(n_first*n_second): probability first is higher, with half credit for ties. The preferred orientation reverses lower-is-better metrics.",
        "paired_test": "Two-sided exact sign permutation of the Wilcoxon signed ranks, matched by seed.",
        "multiplicity": "Holm-adjusted within suite, metric and contrast across configurations.",
        "unit": "One simulation per arm and seed; phases group items by creation time." if args.by_phase
        else "One simulation per arm and seed.",
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
