"""
Entry point: runs config.N_REPLICATIONS independent-day replications of both
the hybrid framework and the pure-FCFS baseline (Chapter 5/6 evaluation),
and writes patient-level, replication-level, and cross-replication summary
results to results/*.csv, plus a console summary table.

Usage:
    python run_experiments.py
"""

import sys
import time
from pathlib import Path

import pandas as pd

from simulation import config
from simulation.metrics import aggregate_replication, summarise_across_replications
from simulation.model_baseline import run_baseline_replication
from simulation.model_hybrid import run_hybrid_replication

RESULTS_DIR = Path(__file__).parent / "results"


def run_all_replications():
    all_patient_records = []
    all_queue_samples = []
    replication_rows = []

    for rep in range(config.N_REPLICATIONS):
        hybrid_records, hybrid_queue_samples, hybrid_busy, hybrid_elapsed = run_hybrid_replication(rep)
        baseline_records, baseline_queue_samples, baseline_busy, baseline_elapsed = run_baseline_replication(rep)

        all_patient_records.extend(hybrid_records)
        all_patient_records.extend(baseline_records)

        replication_rows.append(aggregate_replication(
            hybrid_records, "hybrid", rep, hybrid_busy, config.N_DOCTORS, hybrid_elapsed))
        replication_rows.append(aggregate_replication(
            baseline_records, "baseline", rep, baseline_busy, config.N_DOCTORS, baseline_elapsed))

        for sample in hybrid_queue_samples:
            all_queue_samples.append({**sample, "scenario": "hybrid", "replication": rep})
        for sample in baseline_queue_samples:
            all_queue_samples.append({**sample, "scenario": "baseline", "replication": rep})

        print(f"  replication {rep + 1}/{config.N_REPLICATIONS} complete "
              f"(hybrid n={len(hybrid_records)}, baseline n={len(baseline_records)})", file=sys.stderr)

    return (pd.DataFrame(all_patient_records),
            pd.DataFrame(replication_rows),
            pd.DataFrame(all_queue_samples))


def print_sanity_checks(replication_df: pd.DataFrame) -> None:
    """Non-fatal warnings, not hard assertions -- see Chapter 4/5 Section 7
    of the implementation plan. These give citable evidence in Chapter 6
    that the simulation behaves as theoretically expected."""
    print("\n--- Sanity checks ---")
    max_util = replication_df["doctor_utilisation"].max()
    if max_util > 1.0:
        print(f"  WARNING: doctor_utilisation exceeds 1.0 in at least one replication (max={max_util:.3f})")
    else:
        print(f"  OK: doctor utilisation within [0, 1] across all replications (max={max_util:.3f})")

    hybrid_mean = replication_df.loc[replication_df.scenario == "hybrid", "mean_wait"].mean()
    baseline_mean = replication_df.loc[replication_df.scenario == "baseline", "mean_wait"].mean()
    if hybrid_mean < baseline_mean:
        print(f"  OK: hybrid mean wait ({hybrid_mean:.2f} min) is lower than baseline ({baseline_mean:.2f} min)")
    else:
        print(f"  WARNING: hybrid mean wait ({hybrid_mean:.2f} min) is NOT lower than "
              f"baseline ({baseline_mean:.2f} min) -- investigate before citing this as evidence")

    hybrid = replication_df[replication_df.scenario == "hybrid"]
    em = hybrid["mean_wait_emergency"].mean()
    ur = hybrid["mean_wait_urgent"].mean()
    ro = hybrid["mean_wait_routine"].mean()
    if em <= ur <= ro:
        print(f"  OK: mean wait ordering Emergency ({em:.2f}) <= Urgent ({ur:.2f}) <= Routine ({ro:.2f})")
    else:
        print(f"  WARNING: expected mean wait ordering not observed "
              f"(Emergency={em:.2f}, Urgent={ur:.2f}, Routine={ro:.2f})")


def main():
    RESULTS_DIR.mkdir(exist_ok=True)
    print(f"Running {config.N_REPLICATIONS} replications x 2 scenarios (hybrid, baseline)...", file=sys.stderr)
    start = time.time()

    patient_df, replication_df, queue_df = run_all_replications()
    summary_df = summarise_across_replications(replication_df)

    patient_df.to_csv(RESULTS_DIR / "patient_level.csv", index=False)
    replication_df.to_csv(RESULTS_DIR / "replication_summary.csv", index=False)
    summary_df.to_csv(RESULTS_DIR / "summary.csv", index=False)
    queue_df.to_csv(RESULTS_DIR / "queue_trajectories.csv", index=False)

    elapsed = time.time() - start
    print(f"\nDone in {elapsed:.1f}s. Results written to {RESULTS_DIR}\\", file=sys.stderr)

    display_cols = ["scenario", "n_replications", "throughput_mean", "mean_wait_mean",
                     "mean_wait_ci_low", "mean_wait_ci_high", "doctor_utilisation_mean"]
    print("\n=== Summary (mean across replications, 95% CI) ===")
    print(summary_df[display_cols].to_string(index=False))

    print_sanity_checks(replication_df)
    return patient_df, replication_df, summary_df


if __name__ == "__main__":
    main()
