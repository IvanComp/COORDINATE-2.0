#!/usr/bin/env python3
"""Regenerate every figure and table of the four research questions.

Reads a results folder laid out like the merged LEONARDO campaign
(RQ1/, RQ2/, RQ3/, RQ4/ with runs.csv, plus stats/ when available) and writes
the paper figures and LaTeX tables into one output folder:

    figures/rq1_completion_rate.pdf, rq1_relative_latency.pdf   RQ1 effectiveness
    figures/rq2_objective_weights/rq2_timeline_90d.pdf, ...      RQ2 switches
    figures/rq3_wall_time.pdf                                    RQ3 overhead
    figures/rq4_scalability.pdf                                  RQ4 scalability
    figures/tables/*.tex                                         paper tables
    figures/README.md                                            what was produced

Examples:
    python "Paper Results/make_paper_figures.py" results/leonardo-full-<date>/merged
    python "Paper Results/make_paper_figures.py" "Paper Results" --out /tmp/figures

RQ4 compares hardware profiles. The LEONARDO runs are combined with the Mac
runs in "Paper Results/RQ4/runs.csv" (see --rq4-extra) when they come from the
same RQ4 experiment profile.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pandas as pd  # noqa: E402


def latex_escape(value) -> str:
    text = str(value)
    if "$" in text:
        return text
    for char, repl in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#")):
        text = text.replace(char, repl)
    return text


def write_latex(table: pd.DataFrame, path: Path, caption: str, label: str) -> Path:
    frame = table.reset_index()
    columns = list(frame.columns)
    lines = [
        r"\begin{table}[pos=!htbp]",  # cas-dc (Elsevier) float syntax
        r"\centering",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\small",
        r"\begin{tabular}{" + "l" * (len(columns) - frame.select_dtypes("number").shape[1])
        + "r" * frame.select_dtypes("number").shape[1] + "}",
        r"\toprule",
        " & ".join(latex_escape(c) for c in columns) + r" \\",
        r"\midrule",
    ]
    previous = None
    grouped = frame.iloc[:, 0].duplicated().any()
    for _, row in frame.iterrows():
        cells = [latex_escape(v) for v in row.tolist()]
        if not grouped:
            pass
        elif previous is not None and cells[0] == previous:
            cells[0] = ""
        else:
            if previous is not None:
                lines.append(r"\midrule")
            previous = cells[0]
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
    return path


def count_rows(path: Path) -> int | None:
    if not path.is_file():
        return None
    return int(len(pd.read_csv(path, usecols=[0], low_memory=False)))


def ensure_stats(root: Path, rq: str) -> Path | None:
    stats = root / "stats" / rq
    if (stats / "headline.tex").is_file():
        return stats
    runs = root / rq / "runs.csv"
    if not runs.is_file():
        return None
    subprocess.run([sys.executable, str(HERE / "stats_analysis.py"), "--rq", rq,
                    "--runs", str(runs), "--out", str(stats)], check=True)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, help="Folder with RQ1..RQ4 (e.g. the merged/ campaign folder).")
    parser.add_argument("--out", type=Path, default=None, help="Output folder (default: <results>/../figures).")
    parser.add_argument("--rq4-extra", type=Path, nargs="*", default=None,
                        help='Other RQ4 runs.csv files for further hardware profiles '
                             '(default: "Paper Results/RQ4/runs.csv", the Mac runs).')
    parser.add_argument("--only", default="RQ1,RQ2,RQ3,RQ4", help="Comma-separated subset of RQs.")
    args = parser.parse_args()

    root = args.results.resolve()
    out = (args.out or root.parent / "figures").resolve()
    out.mkdir(parents=True, exist_ok=True)
    tables = out / "tables"
    tables.mkdir(exist_ok=True)
    extra = args.rq4_extra if args.rq4_extra is not None else [HERE / "RQ4" / "runs.csv"]
    extra = [p.resolve() for p in extra if p.resolve() != (root / "RQ4" / "runs.csv")]
    selected = {rq.strip().upper() for rq in args.only.split(",")}

    produced: dict[str, list[str]] = {}
    errors: dict[str, str] = {}

    def step(rq: str, func):
        if rq not in selected:
            return
        print(f"--- {rq}", flush=True)
        try:
            paths = [Path(p) for p in func() if p]
            produced[rq] = [str(p.relative_to(out)) if p.is_relative_to(out) else str(p) for p in paths]
            for p in produced[rq]:
                print(f"    {p}")
        except Exception as exc:  # keep going: one missing dataset must not hide the others
            errors[rq] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()

    def rq1():
        import plot_rq1_paper
        paths = list(plot_rq1_paper.generate(root, out))
        stats = ensure_stats(root, "RQ1")
        if stats:
            shutil.copy2(stats / "headline.tex", tables / "rq1_headline.tex")
            shutil.copy2(stats / "report.md", tables / "rq1_stats_report.md")
            paths += [tables / "rq1_headline.tex", tables / "rq1_stats_report.md"]
        return paths

    def rq2():
        import plot_rq2_objective_weights as plot_rq2
        figures, table = plot_rq2.generate(root / "RQ2", out / "rq2_objective_weights")
        tex = write_latex(table, tables / "rq2_switches.tex",
                          "Share of DA switches towards each mechanism in each fault window [\\%].",
                          "tab:rq2_switches")
        return [*figures, out / "rq2_objective_weights" / "rq2_switch_statistics.csv", tex]

    def rq3():
        import plot_rq3_paper
        figures, table = plot_rq3_paper.generate(root, out)
        tex = write_latex(table, tables / "rq3_overhead.tex",
                          "Runtime overhead of Dynamic Adaptation.", "tab:rq3_overhead")
        return [*figures, out / "rq3_adaptation_overhead.csv", tex]

    def rq4():
        import plot_rq4_paper
        figures, _ = plot_rq4_paper.generate(root, out, tuple(extra))
        runs = plot_rq4_paper.load_runs(root / "RQ4" / "runs.csv", tuple(extra))
        summary = (runs.groupby(["machine", "coord_label"])
                   .agg(runs=("wall_time_s", "size"), wall_time_s=("wall_time_s", "mean"),
                        event_count=("event_count", "mean"), trace_mb=("total_output_size_mb", "mean"))
                   .round(2))
        summary.to_csv(out / "rq4_profiles.csv")
        return [*figures, out / "rq4_profiles.csv"]

    step("RQ1", rq1)
    step("RQ2", rq2)
    step("RQ3", rq3)
    step("RQ4", rq4)

    revision = (root / "git_revision.txt").read_text().strip() if (root / "git_revision.txt").is_file() else "-"
    counts = {rq: count_rows(root / rq / "runs.csv") for rq in ("RQ1", "RQ2", "RQ3", "RQ4", "FAULTS")}
    lines = [
        "# Figure e tabelle del paper",
        "",
        f"Generate il {datetime.now():%Y-%m-%d %H:%M} da `{root}`.",
        f"Revisione del codice della campagna: `{revision}`.",
        "",
        "| Dataset | Righe in runs.csv |",
        "|---|---:|",
        *[f"| {rq} | {n if n is not None else 'assente'} |" for rq, n in counts.items()],
        "",
    ]
    if extra:
        lines += ["Profili hardware aggiuntivi per RQ4: " + ", ".join(f"`{p}`" for p in extra), ""]
    for rq in ("RQ1", "RQ2", "RQ3", "RQ4"):
        if rq in produced:
            lines += [f"## {rq}", "", *[f"- `{p}`" for p in produced[rq]], ""]
        elif rq in errors:
            lines += [f"## {rq}", "", f"Non generato: {errors[rq]}", ""]
    (out / "README.md").write_text("\n".join(lines))
    (out / "status.json").write_text(json.dumps({"produced": produced, "errors": errors}, indent=2))
    print(f"\nOutput: {out}")
    if errors:
        print("Errori: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
