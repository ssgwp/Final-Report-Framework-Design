"""
Generates PNG charts from results/*.csv (Chapter 3's four evaluation
metrics: waiting time, queue length/congestion, doctor utilisation,
throughput) for use in Chapter 5/6. Run run_experiments.py first.

Usage:
    python generate_plots.py
"""

import sys
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.use("Agg")

RESULTS_DIR = Path(__file__).parent / "results"
PLOTS_DIR = RESULTS_DIR / "plots"

SCENARIO_COLOURS = {"hybrid": "#2c5282", "baseline": "#b5651d"}
SCENARIO_LABELS = {"hybrid": "Hybrid framework", "baseline": "Pure FCFS baseline"}
DPI = 200


def _require_results():
    required = ["patient_level.csv", "replication_summary.csv", "summary.csv", "queue_trajectories.csv"]
    missing = [f for f in required if not (RESULTS_DIR / f).exists()]
    if missing:
        print(f"Missing {missing} in {RESULTS_DIR} -- run `python run_experiments.py` first.", file=sys.stderr)
        sys.exit(1)


def plot_four_metrics_summary(summary_df: pd.DataFrame) -> None:
    """One 2x2 panel covering all four Chapter 3 metrics: mean waiting time,
    queue length (peak total across the day), doctor utilisation, throughput
    -- hybrid vs baseline, with 95% CI error bars where available."""
    fig, axes = plt.subplots(2, 2, figsize=(10, 8))
    scenarios = ["baseline", "hybrid"]
    colours = [SCENARIO_COLOURS[s] for s in scenarios]
    labels = [SCENARIO_LABELS[s] for s in scenarios]
    x = np.arange(len(scenarios))

    def bar_with_ci(ax, mean_col, low_col, high_col, title, ylabel):
        rows = summary_df.set_index("scenario").loc[scenarios]
        means = rows[mean_col].to_numpy()
        err_low = means - rows[low_col].to_numpy()
        err_high = rows[high_col].to_numpy() - means
        ax.bar(x, means, color=colours, width=0.55, yerr=[err_low, err_high], capsize=6)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_title(title, fontsize=11)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)

    bar_with_ci(axes[0, 0], "mean_wait_mean", "mean_wait_ci_low", "mean_wait_ci_high",
                "Average patient waiting time", "Minutes")
    bar_with_ci(axes[0, 1], "doctor_utilisation_mean", "doctor_utilisation_ci_low",
                "doctor_utilisation_ci_high", "Doctor utilisation", "Fraction of time busy")
    bar_with_ci(axes[1, 0], "throughput_mean", "throughput_ci_low", "throughput_ci_high",
                "Patient throughput", "Patients served per day")

    ax = axes[1, 1]
    congestion = _mean_peak_queue_length()
    ax.bar(x, [congestion[s] for s in scenarios], color=colours, width=0.55)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_title("Peak queue length (mean across replications)", fontsize=11)
    ax.set_ylabel("Patients waiting")
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)

    fig.suptitle("Chapter 3 evaluation metrics: hybrid framework vs pure-FCFS baseline\n(mean across replications, 95% CI where applicable)",
                 fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(PLOTS_DIR / "01_four_metrics_summary.png", dpi=DPI)
    plt.close(fig)


def _mean_peak_queue_length() -> dict:
    queue_df = pd.read_csv(RESULTS_DIR / "queue_trajectories.csv")
    peak_per_rep = queue_df.groupby(["scenario", "replication"])["total"].max().reset_index()
    return peak_per_rep.groupby("scenario")["total"].mean().to_dict()


def plot_wait_by_patient_class(replication_df: pd.DataFrame) -> None:
    """Mean wait by triage class under the hybrid model, against the flat
    baseline mean as a reference line -- shows the prioritisation effect
    directly (Section 4.4.2/4.4.4)."""
    hybrid = replication_df[replication_df.scenario == "hybrid"]
    baseline_mean = replication_df.loc[replication_df.scenario == "baseline", "mean_wait"].mean()

    classes = ["mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine"]
    class_labels = ["Emergency", "Urgent", "Routine"]
    means = [hybrid[c].mean() for c in classes]
    errs = [hybrid[c].std() for c in classes]

    fig, ax = plt.subplots(figsize=(7, 5))
    bars = ax.bar(class_labels, means, yerr=errs, capsize=6, color="#2c5282", width=0.55)
    ax.axhline(baseline_mean, color="#b5651d", linestyle="--", linewidth=1.5,
               label=f"Baseline overall mean ({baseline_mean:.1f} min)")
    ax.set_ylabel("Mean waiting time (minutes)")
    ax.set_title("Hybrid framework: mean waiting time by triage class")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)
    for bar, mean in zip(bars, means):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{mean:.1f}",
                ha="center", va="bottom", fontsize=9)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "02_wait_by_patient_class.png", dpi=DPI)
    plt.close(fig)


def plot_wait_distribution(patient_df: pd.DataFrame) -> None:
    """Overlaid waiting-time distributions across all replications, hybrid
    vs baseline -- shows the mean-vs-median / right-skew effect discussed
    in Chapter 6."""
    fig, ax = plt.subplots(figsize=(8, 5))
    max_wait = patient_df["wait_time"].quantile(0.99)
    bins = np.linspace(0, max_wait, 40)
    for scenario in ["baseline", "hybrid"]:
        waits = patient_df.loc[patient_df.scenario == scenario, "wait_time"]
        ax.hist(waits, bins=bins, alpha=0.55, density=True, label=SCENARIO_LABELS[scenario],
                color=SCENARIO_COLOURS[scenario])
        ax.axvline(waits.median(), color=SCENARIO_COLOURS[scenario], linestyle=":", linewidth=1.5)
    ax.set_xlabel("Waiting time (minutes)")
    ax.set_ylabel("Density")
    ax.set_title("Distribution of patient waiting time (dotted lines = median)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "03_wait_time_distribution.png", dpi=DPI)
    plt.close(fig)


def plot_queue_length_over_time() -> None:
    """Mean total queue length across replications, sampled every
    config.QUEUE_SAMPLE_INTERVAL_MINUTES -- congestion over the course of
    the operating day."""
    queue_df = pd.read_csv(RESULTS_DIR / "queue_trajectories.csv")
    fig, ax = plt.subplots(figsize=(9, 5))
    for scenario in ["baseline", "hybrid"]:
        subset = queue_df[queue_df.scenario == scenario]
        trajectory = subset.groupby("t")["total"].mean()
        ax.plot(trajectory.index, trajectory.values, label=SCENARIO_LABELS[scenario],
                color=SCENARIO_COLOURS[scenario], linewidth=1.8)
    ax.set_xlabel("Simulated time (minutes since 08:00)")
    ax.set_ylabel("Total patients waiting")
    ax.set_title("Queue length / congestion over the operating day (mean across replications)")
    ax.legend()
    ax.grid(alpha=0.3)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "04_queue_length_over_time.png", dpi=DPI)
    plt.close(fig)


def main():
    _require_results()
    PLOTS_DIR.mkdir(exist_ok=True)

    patient_df = pd.read_csv(RESULTS_DIR / "patient_level.csv")
    replication_df = pd.read_csv(RESULTS_DIR / "replication_summary.csv")
    summary_df = pd.read_csv(RESULTS_DIR / "summary.csv")

    plot_four_metrics_summary(summary_df)
    plot_wait_by_patient_class(replication_df)
    plot_wait_distribution(patient_df)
    plot_queue_length_over_time()

    print(f"Wrote 4 charts to {PLOTS_DIR}\\")


if __name__ == "__main__":
    main()
