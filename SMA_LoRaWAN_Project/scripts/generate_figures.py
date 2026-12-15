
"""Generate tables, figures and LaTeX results from completed simulations."""

from pathlib import Path
import csv
import json
import shutil
import sys

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scipy.stats import t as student_t


# ============================================================
# 1. PATHS AND EXPERIMENT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

RESULTS_DIR = ROOT / "results"
MAIN_RAW_DIR = RESULTS_DIR / "raw"
FAILURE_RAW_DIR = RESULTS_DIR / "failure" / "raw"

FIGURES_DIR = RESULTS_DIR / "figures"
ARTICLE_DIR = ROOT / "article"
ARTICLE_FIGURES_DIR = ARTICLE_DIR / "figures"

for folder in (
    RESULTS_DIR,
    FIGURES_DIR,
    ARTICLE_DIR,
    ARTICLE_FIGURES_DIR,
):
    folder.mkdir(parents=True, exist_ok=True)

DEVICE_SIZES = [100, 500, 1000]
SEEDS = [11, 22, 33, 44, 55]

POLICIES = [
    "selfish",
    "nash",
    "consensus",
    "centralized",
]

LABELS = {
    "selfish": "Uncoordinated",
    "nash": "Feasible Nash",
    "consensus": "Consensus",
    "centralized": "Social optimum",
}

COLORS = {
    "selfish": "#b3815a",
    "nash": "#41698c",
    "consensus": "#267666",
    "centralized": "#8a69a3",
}


# ============================================================
# 2. LOAD RUNS
# ============================================================

def load_runs(directory):
    """Load all run.json files from one results directory."""

    if not directory.exists():
        raise FileNotFoundError(
            f"Results directory not found: {directory}"
        )

    files = sorted(directory.glob("*/run.json"))
    runs = []

    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Cannot read {path}"
            ) from exc

        data["_source_file"] = str(path)
        runs.append(data)

    return runs


main_runs = load_runs(MAIN_RAW_DIR)
failure_runs = load_runs(FAILURE_RAW_DIR)


# ============================================================
# 3. VALIDATE EXPERIMENT COMPLETENESS
# ============================================================

def validate_main_runs(runs):
    """Require exactly one run for every size/seed/policy."""

    observed = set()

    for run in runs:
        for key in ("n", "seed", "strategy", "metrics"):
            if key not in run:
                raise ValueError(
                    f"Missing '{key}' in {run['_source_file']}"
                )

        identifier = (
            run["n"],
            run["seed"],
            run["strategy"],
        )

        if identifier in observed:
            raise ValueError(
                f"Duplicate main experiment: {identifier}"
            )

        observed.add(identifier)

    expected = {
        (n, seed, policy)
        for n in DEVICE_SIZES
        for seed in SEEDS
        for policy in POLICIES
    }

    missing = expected - observed
    unexpected = observed - expected

    if missing or unexpected:
        raise ValueError(
            "Main campaign is incomplete.\n"
            f"Missing: {sorted(missing)}\n"
            f"Unexpected: {sorted(unexpected)}"
        )


def validate_failure_runs(runs):
    """Require five 500-device consensus failure experiments."""

    observed_seeds = set()

    for run in runs:
        if run.get("n") != 500:
            raise ValueError(
                "Failure experiments must use 500 devices."
            )

        if run.get("strategy") != "consensus-failure":
            raise ValueError(
                "Unexpected strategy in failure experiment: "
                f"{run.get('strategy')}"
            )

        if not run.get("failure"):
            raise ValueError(
                f"Failure metadata missing in {run['_source_file']}"
            )

        seed = run.get("seed")

        if seed in observed_seeds:
            raise ValueError(
                f"Duplicate failure seed: {seed}"
            )

        observed_seeds.add(seed)

    if observed_seeds != set(SEEDS):
        raise ValueError(
            "Failure seeds do not match expected seeds. "
            f"Found: {sorted(observed_seeds)}"
        )


validate_main_runs(main_runs)
validate_failure_runs(failure_runs)

print(f"Main experiments: {len(main_runs)}")
print(f"Failure experiments: {len(failure_runs)}")


# ============================================================
# 4. VALIDATE METRICS
# ============================================================

METRIC_KEYS = [
    "pdr",
    "pdr_critical",
    "pdr_telemetry",
    "energy_per_received_j",
    "utility_total",
    "jain_pdr",
    "active",
]

RUN_KEYS = [
    "rounds",
    "consensus_iterations",
    "mqtt_published",
]


def validate_metrics(runs):
    for run in runs:
        metrics = run.get("metrics", {})

        for key in METRIC_KEYS:
            if key not in metrics or metrics[key] is None:
                raise ValueError(
                    f"Missing metric '{key}' in "
                    f"{run['_source_file']}"
                )

        for key in RUN_KEYS:
            if key not in run:
                raise ValueError(
                    f"Missing run field '{key}' in "
                    f"{run['_source_file']}"
                )


validate_metrics(main_runs)
validate_metrics(failure_runs)


# ============================================================
# 5. PLOT STYLE
# ============================================================

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.18,
    "pdf.fonttype": 42,
    "figure.dpi": 150,
})


# ============================================================
# 6. STATISTICAL SUMMARY
# ============================================================

rows = []

for n in DEVICE_SIZES:
    for policy in POLICIES:

        selected = [
            run for run in main_runs
            if run["n"] == n
            and run["strategy"] == policy
        ]

        if len(selected) != len(SEEDS):
            raise ValueError(
                f"Expected {len(SEEDS)} runs for "
                f"n={n}, policy={policy}; "
                f"found {len(selected)}."
            )

        row = {
            "n": n,
            "strategy": policy,
            "replicates": len(selected),
        }

        for key in METRIC_KEYS:
            values = np.asarray(
                [run["metrics"][key] for run in selected],
                dtype=float,
            )

            if not np.all(np.isfinite(values)):
                raise ValueError(
                    f"Non-finite values for {key}, "
                    f"n={n}, policy={policy}"
                )

            mean = float(values.mean())
            sd = float(values.std(ddof=1))

            ci95 = float(
                student_t.ppf(0.975, len(values) - 1)
                * sd
                / np.sqrt(len(values))
            )

            row[f"{key}_mean"] = mean
            row[f"{key}_sd"] = sd
            row[f"{key}_ci95_half"] = ci95

        for key in RUN_KEYS:
            values = np.asarray(
                [run[key] for run in selected],
                dtype=float,
            )

            row[f"{key}_mean"] = float(values.mean())
            row[f"{key}_sd"] = float(values.std(ddof=1))

        rows.append(row)


def get_row(n, policy):
    return next(
        row for row in rows
        if row["n"] == n
        and row["strategy"] == policy
    )


# ============================================================
# 7. SAVE SUMMARY FILES
# ============================================================

summary_csv = RESULTS_DIR / "summary.csv"

with summary_csv.open(
    "w",
    newline="",
    encoding="utf-8",
) as file:
    writer = csv.DictWriter(
        file,
        fieldnames=list(rows[0].keys()),
    )
    writer.writeheader()
    writer.writerows(rows)


summary_json = RESULTS_DIR / "summary.json"

summary_json.write_text(
    json.dumps(rows, indent=2, allow_nan=False),
    encoding="utf-8",
)


# ============================================================
# 8. FIGURE SAVING
# ============================================================

def save_figure(fig, name):
    """Save one figure in PDF and PNG formats."""

    fig.tight_layout()

    fig.savefig(
        FIGURES_DIR / f"{name}.pdf",
        bbox_inches="tight",
    )

    fig.savefig(
        FIGURES_DIR / f"{name}.png",
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)


# ============================================================
# 9. GLOBAL PDR AND CRITICAL PDR
# ============================================================

for metric, filename, ylabel in [
    ("pdr", "density_pdr", "Expected global PDR"),
    ("pdr_critical", "critical_pdr", "Expected alarm PDR"),
]:

    fig, ax = plt.subplots(figsize=(4.8, 3.2))

    for policy in POLICIES:
        means = [
            get_row(n, policy)[f"{metric}_mean"]
            for n in DEVICE_SIZES
        ]

        errors = [
            get_row(n, policy)[f"{metric}_sd"]
            for n in DEVICE_SIZES
        ]

        ax.errorbar(
            DEVICE_SIZES,
            means,
            yerr=errors,
            marker="o",
            markersize=4,
            capsize=3,
            color=COLORS[policy],
            label=LABELS[policy],
        )

    ax.set(
        xlabel="Offered devices",
        ylabel=ylabel,
        ylim=(0, 1.05),
        xticks=DEVICE_SIZES,
    )

    ax.legend(fontsize=7, loc="lower left")
    save_figure(fig, filename)


# ============================================================
# 10. CONVERGENCE FIGURE
# ============================================================

fig, ax = plt.subplots(figsize=(4.8, 3.2))

x = np.arange(len(DEVICE_SIZES))
width = 0.30

for index, policy in enumerate(("nash", "consensus")):
    means = [
        get_row(n, policy)["rounds_mean"]
        for n in DEVICE_SIZES
    ]

    errors = [
        get_row(n, policy)["rounds_sd"]
        for n in DEVICE_SIZES
    ]

    ax.bar(
        x + (index - 0.5) * width,
        means,
        width,
        yerr=errors,
        label=LABELS[policy],
        color=COLORS[policy],
        capsize=3,
    )


failure_values = np.asarray(
    [run["rounds"] for run in failure_runs],
    dtype=float,
)

ax.errorbar(
    1.35,
    failure_values.mean(),
    yerr=failure_values.std(ddof=1),
    fmt="D",
    color="#a65b4c",
    capsize=4,
    label="Consensus with gateway failure",
)

ax.set(
    xticks=x,
    xticklabels=["100", "500", "1,000"],
    xlabel="Offered devices",
    ylabel="Decision rounds",
)

ax.legend(fontsize=7)
save_figure(fig, "convergence")


# ============================================================
# 11. ENERGY AND FAIRNESS
# ============================================================

fig, (ax1, ax2) = plt.subplots(
    1,
    2,
    figsize=(6.0, 3.2),
)

x = np.arange(len(POLICIES))

ax1.bar(
    x,
    [
        get_row(1000, policy)["energy_per_received_j_mean"]
        for policy in POLICIES
    ],
    color=[COLORS[p] for p in POLICIES],
)

ax1.set(
    ylabel="Expected TX J / received packet",
    xticks=x,
    xticklabels=["U", "N", "C", "O"],
)

ax2.bar(
    x,
    [
        get_row(1000, policy)["jain_pdr_mean"]
        for policy in POLICIES
    ],
    color=[COLORS[p] for p in POLICIES],
)

ax2.set(
    ylabel="Jain reception fairness",
    ylim=(0, 1),
    xticks=x,
    xticklabels=["U", "N", "C", "O"],
)

fig.supxlabel(
    "U: uncoordinated | N: Nash | C: consensus | O: optimum",
    fontsize=7,
)

save_figure(fig, "energy_fairness")


# ============================================================
# 12. UTILITY TRAJECTORY
# ============================================================

fig, ax = plt.subplots(figsize=(4.8, 3.2))

for policy in ("nash", "consensus"):
    matching = [
        run for run in main_runs
        if run["n"] == 500
        and run["seed"] == 11
        and run["strategy"] == policy
    ]

    if len(matching) != 1:
        raise ValueError(
            f"Expected exactly one run for {policy}."
        )

    history = matching[0].get("history")

    if not history:
        raise ValueError(
            f"Missing utility history for {policy}."
        )

    ax.plot(
        range(len(history)),
        [item["utility_total"] for item in history],
        marker="o",
        markersize=3,
        label=LABELS[policy],
        color=COLORS[policy],
    )

ax.set(
    xlabel="Decision round",
    ylabel="Total utility",
)

ax.legend()
save_figure(fig, "utility_trajectory")


# ============================================================
# 13. ARTICLE LATEX MACROS
# ============================================================

central_optimum = get_row(
    1000,
    "centralized",
)["utility_total_mean"]

nash_utilities = np.asarray([
    run["metrics"]["utility_total"]
    for run in main_runs
    if run["n"] == 1000
    and run["strategy"] == "nash"
], dtype=float)

if len(nash_utilities) != len(SEEDS):
    raise ValueError("Incorrect number of large Nash runs.")

if np.any(nash_utilities == 0):
    raise ValueError(
        "Cannot calculate optimum/Nash ratios: zero Nash utility."
    )

ratios = central_optimum / nash_utilities

failure_mix = np.asarray(
    [run["consensus_iterations"] for run in failure_runs],
    dtype=float,
)

failure_pdr = np.asarray(
    [run["metrics"]["pdr"] for run in failure_runs],
    dtype=float,
)

macros = {
    "MainRuns": len(main_runs),
    "FailureRuns": len(failure_runs),
    "LargeRatio": f"{np.mean(ratios):.3f}",
    "SelfishPDR": f"{get_row(1000, 'selfish')['pdr_mean']:.3f}",
    "NashPDR": f"{get_row(1000, 'nash')['pdr_mean']:.3f}",
    "CentralPDR": f"{get_row(1000, 'centralized')['pdr_mean']:.3f}",
    "ConsensusRounds": f"{get_row(500, 'consensus')['rounds_mean']:.1f}",
    "NashRounds": f"{get_row(500, 'nash')['rounds_mean']:.1f}",
    "FailureRounds": f"{failure_values.mean():.1f}",
    "FailureMix": f"{failure_mix.mean():.1f}",
    "FailurePDR": f"{failure_pdr.mean():.3f}",
}

macro_lines = [
    f"\\newcommand{{\\{key}}}{{{value}}}"
    for key, value in macros.items()
]

macro_file = ARTICLE_DIR / "generated_results.tex"

macro_file.write_text(
    "\n".join(macro_lines) + "\n",
    encoding="utf-8",
)


# ============================================================
# 14. LATEX RESULTS TABLE
# ============================================================

table_lines = [
    r"\begin{table*}[t]",
    r"\caption{Executed analytical simulation results, means over five seeds.}",
    r"\label{tab:results}",
    r"\centering\small",
    r"\begin{tabular}{rlrrrrrr}",
    r"\toprule",
    r"$N$ & Policy & Global PDR & Alarm PDR & TX J / recv. & Welfare & Jain & Rounds\\",
    r"\midrule",
]

for row in rows:
    table_lines.append(
        f"{row['n']} & "
        f"{LABELS[row['strategy']]} & "
        f"{row['pdr_mean']:.3f} & "
        f"{row['pdr_critical_mean']:.3f} & "
        f"{row['energy_per_received_j_mean']:.4f} & "
        f"{row['utility_total_mean']:.2f} & "
        f"{row['jain_pdr_mean']:.3f} & "
        f"{row['rounds_mean']:.1f}\\\\"
    )

table_lines.extend([
    r"\bottomrule",
    r"\end{tabular}",
    r"\end{table*}",
])

table_file = ARTICLE_DIR / "results_table.tex"

table_file.write_text(
    "\n".join(table_lines) + "\n",
    encoding="utf-8",
)


# ============================================================
# 15. COPY FIGURES TO ARTICLE
# ============================================================

for pdf_file in FIGURES_DIR.glob("*.pdf"):
    shutil.copy2(
        pdf_file,
        ARTICLE_FIGURES_DIR / pdf_file.name,
    )


# ============================================================
# 16. COMPLETION SUMMARY
# ============================================================

summary = {
    "main_runs": len(main_runs),
    "failure_runs": len(failure_runs),
    "summary_csv": str(summary_csv),
    "summary_json": str(summary_json),
    "figures_directory": str(FIGURES_DIR),
    "article_figures_directory": str(ARTICLE_FIGURES_DIR),
    "macros_file": str(macro_file),
    "results_table": str(table_file),
    "macros": macros,
}

print(json.dumps(summary, indent=2))
